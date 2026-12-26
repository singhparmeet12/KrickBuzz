"""
Atomic sliding-window chat rate limiter (5 messages per user per 10 seconds).

Production uses Redis Sorted Sets (`ZSET`) driven by an atomic Lua script so
concurrent requests across multiple Django workers cannot bypass the limit.
When moderation rejects (422) or fails (503), callers release the reservation
token so rejected/failed attempts do not consume accepted-message quota.

In production (DJANGO_DEBUG=false), missing or unreachable Redis fails closed
with `RateLimiterUnavailableError` (HTTP 503). An in-process locked fallback is
enabled ONLY when DJANGO_DEBUG=true and REDIS_URL is unset.
"""

from collections import defaultdict, deque
from dataclasses import dataclass
import logging
import math
import threading
import time
import uuid

from django.conf import settings
import redis

logger = logging.getLogger(__name__)

# Atomically prune expired timestamps, enforce limit, and reserve a slot.
# Returns {allowed (0|1), retry_after_ms (int)}.
_SLIDING_WINDOW_RESERVE_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local token = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now_ms - window_ms)
local count = redis.call('ZCARD', key)

if count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_ms = window_ms
    if #oldest >= 2 then
        local oldest_ms = tonumber(oldest[2])
        retry_ms = math.max(1, (oldest_ms + window_ms) - now_ms)
    end
    return {0, math.ceil(retry_ms)}
end

redis.call('ZADD', key, now_ms, token)
redis.call('PEXPIRE', key, window_ms + 2000)
return {1, 0}
"""


class RateLimiterUnavailableError(RuntimeError):
    """Raised when the distributed rate limiter cannot be reached in production."""


@dataclass(frozen=True)
class RateLimitResult:
    """Result of checking/reserving a single message slot."""

    allowed: bool
    retry_after_seconds: int
    token: str | None = None


class RedisChatRateLimiter:
    """Multi-worker safe sliding-window limiter backed by Redis Lua scripting."""

    def __init__(self, redis_client, *, max_messages: int, window_seconds: int):
        self.redis = redis_client
        self.max_messages = max_messages
        self.window_seconds = window_seconds
        self.window_ms = window_seconds * 1000

    def _key(self, user_id: str) -> str:
        return f"krikbuzz:chat:rl:{user_id}"

    def check_and_reserve(self, user_id: str) -> RateLimitResult:
        token = str(uuid.uuid4())
        now_ms = int(time.time() * 1000)
        try:
            allowed, retry_ms = self.redis.eval(
                _SLIDING_WINDOW_RESERVE_LUA,
                1,
                self._key(user_id),
                str(now_ms),
                str(self.window_ms),
                str(self.max_messages),
                token,
            )
        except Exception as exc:
            logger.exception("Redis chat rate limiter error for user=%s.", user_id)
            raise RateLimiterUnavailableError("Rate limiter unavailable.") from exc

        if int(allowed) == 1:
            return RateLimitResult(allowed=True, retry_after_seconds=0, token=token)

        retry_seconds = max(1, math.ceil(int(retry_ms) / 1000.0))
        return RateLimitResult(allowed=False, retry_after_seconds=retry_seconds, token=None)

    def release(self, user_id: str, token: str | None) -> None:
        if not token:
            return
        try:
            self.redis.zrem(self._key(user_id), token)
        except Exception:
            logger.warning("Failed to release rate-limit slot for user=%s.", user_id)


class LocalDevChatRateLimiter:
    """
    Thread-safe in-process fallback ONLY for local development (DJANGO_DEBUG=true).

    Never used when DJANGO_DEBUG is false.
    """

    def __init__(self, *, max_messages: int, window_seconds: int):
        self.max_messages = max_messages
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[tuple[float, str]]] = defaultdict(deque)
        self._warned = False

    def reset(self) -> None:
        """Clear in-memory buckets (used by automated unit tests)."""
        with self._lock:
            self._buckets.clear()

    def check_and_reserve(self, user_id: str) -> RateLimitResult:
        if not self._warned:
            logger.warning(
                "Using LocalDevChatRateLimiter (REDIS_URL unset, DEBUG=true). "
                "Do NOT use in production."
            )
            self._warned = True

        now = time.monotonic()
        cutoff = now - self.window_seconds

        with self._lock:
            bucket = self._buckets[user_id]
            while bucket and bucket[0][0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_messages:
                oldest_ts = bucket[0][0]
                retry_seconds = max(1, math.ceil((oldest_ts + self.window_seconds) - now))
                return RateLimitResult(
                    allowed=False,
                    retry_after_seconds=retry_seconds,
                    token=None,
                )

            token = str(uuid.uuid4())
            bucket.append((now, token))
            return RateLimitResult(allowed=True, retry_after_seconds=0, token=token)

    def release(self, user_id: str, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            bucket = self._buckets.get(user_id)
            if not bucket:
                return
            self._buckets[user_id] = deque(
                item for item in bucket if item[1] != token
            )


_local_dev_limiter: LocalDevChatRateLimiter | None = None
_redis_client_cache = None


def reset_local_dev_limiter() -> None:
    """Reset the module-level DEBUG fallback limiter (for unit test isolation)."""
    global _local_dev_limiter
    if _local_dev_limiter is not None:
        _local_dev_limiter.reset()


def get_chat_rate_limiter():
    """Return Redis limiter when configured, or DEBUG-only local fallback."""
    global _local_dev_limiter, _redis_client_cache

    max_messages = int(getattr(settings, "CHAT_RATE_LIMIT_MAX_MESSAGES", 5))
    window_seconds = int(getattr(settings, "CHAT_RATE_LIMIT_WINDOW_SECONDS", 10))
    redis_url = getattr(settings, "REDIS_URL", "").strip()

    if redis_url:
        if _redis_client_cache is None:
            _redis_client_cache = redis.from_url(
                redis_url,
                decode_responses=True,
                socket_timeout=3,
            )
        return RedisChatRateLimiter(
            _redis_client_cache,
            max_messages=max_messages,
            window_seconds=window_seconds,
        )

    if not settings.DEBUG:
        logger.error("Chat rate limiter unavailable: REDIS_URL unset while DEBUG=false.")
        raise RateLimiterUnavailableError("Rate limiter unavailable.")

    if (
        _local_dev_limiter is None
        or _local_dev_limiter.max_messages != max_messages
        or _local_dev_limiter.window_seconds != window_seconds
    ):
        _local_dev_limiter = LocalDevChatRateLimiter(
            max_messages=max_messages,
            window_seconds=window_seconds,
        )
    return _local_dev_limiter
