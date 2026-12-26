"""
Distributed leader locking for the continuous ball simulator.

Uses Redis `SET key token NX EX ttl` for acquisition and atomic Lua scripts
for renewal and release so a worker can never renew or delete another worker's
lock after a pause or crash.
"""

import logging
import uuid

logger = logging.getLogger(__name__)

# Atomically renew TTL only if the caller still owns the lock token.
_RENEW_LUA = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("EXPIRE", KEYS[1], ARGV[2])
else
    return 0
end
"""

# Atomically delete the lock only if the caller still owns the lock token.
_RELEASE_LUA = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("DEL", KEYS[1])
else
    return 0
end
"""


class RedisLeaderLock:
    """Single-leader distributed lock backed by Redis."""

    def __init__(self, redis_client, key: str, ttl_seconds: int = 15):
        self.redis = redis_client
        self.key = key
        self.ttl_seconds = ttl_seconds
        self.token = str(uuid.uuid4())
        self._held = False

    def acquire(self) -> bool:
        acquired = bool(
            self.redis.set(self.key, self.token, nx=True, ex=self.ttl_seconds)
        )
        self._held = acquired
        return acquired

    def renew(self) -> bool:
        if not self._held:
            return False
        renewed = bool(
            self.redis.eval(_RENEW_LUA, 1, self.key, self.token, str(self.ttl_seconds))
        )
        if not renewed:
            self._held = False
        return renewed

    def release(self) -> bool:
        if not self._held:
            return False
        released = bool(self.redis.eval(_RELEASE_LUA, 1, self.key, self.token))
        self._held = False
        return released


class LocalDevNoOpLock:
    """
    Explicitly single-process fallback for local development when REDIS_URL is unset.

    Must NEVER be used in production multi-instance deployments.
    """

    def __init__(self, key: str):
        self.key = key
        self._held = False

    def acquire(self) -> bool:
        logger.warning(
            "Using LocalDevNoOpLock for '%s' (REDIS_URL unset). "
            "Do NOT run multiple simulator instances without Redis.",
            self.key,
        )
        self._held = True
        return True

    def renew(self) -> bool:
        return self._held

    def release(self) -> bool:
        self._held = False
        return True
