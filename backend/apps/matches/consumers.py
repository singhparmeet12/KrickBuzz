"""
Native Django Channels WebSocket consumer for live match deliveries.

Endpoint:
    /ws?matchId=<id>&since=<seq>

Race-safe replay algorithm:
1. Validate `matchId` (existence + safe format) and `since` (non-negative int).
2. Enable buffering mode (`_replaying = True`, `_buffer = []`) BEFORE subscribing.
3. Join the Redis/Channels match group so no live commits after this point are lost.
4. Accept the WebSocket connection.
5. Stream persisted Ball rows with `seq > since` in bounded ascending batches.
6. Drain `_buffer` sorted by `seq ASC`, deduplicating anything `<= _last_sent_seq`,
   looping until `_buffer` is empty, then atomically flip `_replaying = False`
   with no `await` in between.
7. Forward subsequent live events strictly when `seq > _last_sent_seq`.

The match feed is publicly readable and strictly server-to-client.
"""

import asyncio
import logging
import time
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings
from django.db import connection

from .models import Ball, Match
from .realtime import is_valid_match_id, match_group_name
from .services import build_ball_ws_message, build_scoreboard_payload, serialize_ball_record

logger = logging.getLogger(__name__)

# Bounded batch size prevents huge replays from exhausting memory while the
# loop guarantees zero skipped events.
REPLAY_BATCH_SIZE = 200

# Short positive-only TTL cache for match existence so burst WebSocket
# handshakes (e.g. 50 simultaneous fans) don't stall on redundant DB queries.
_MATCH_EXISTS_CACHE: dict[str, float] = {}
_MATCH_EXISTS_CACHE_MAX_SIZE = 256
_DEFAULT_MATCH_CACHE_TTL_SECONDS = 30.0

# In-flight singleflight map coalesces simultaneous identical replay queries
# (match_id, since, include_match_payload) -> asyncio.Task[(match_payload, list[dict])]
# so 50 clients connecting at the exact same millisecond issue ONE DB query.
_INFLIGHT_REPLAYS: dict[tuple[str, int, bool], asyncio.Task] = {}
_INFLIGHT_EXISTS: dict[str, asyncio.Task] = {}


def clear_ws_caches() -> None:
    """Clear positive match-existence cache (useful in tests)."""
    _MATCH_EXISTS_CACHE.clear()


def _match_cache_ttl() -> float:
    if getattr(settings, "TESTING", False):
        return 0.0
    return float(getattr(settings, "MATCH_WS_CACHE_TTL_SECONDS", _DEFAULT_MATCH_CACHE_TTL_SECONDS))


async def _run_db(func, *args, **kwargs):
    """Run a sync DB helper concurrently on PostgreSQL, safely serialized on SQLite."""
    thread_sensitive = connection.vendor != "postgresql"
    return await database_sync_to_async(func, thread_sensitive=thread_sensitive)(*args, **kwargs)

WS_CLOSE_BAD_REQUEST = 4400
WS_CLOSE_NOT_FOUND = 4404
WS_CLOSE_SERVER_ERROR = 1011


class MatchConsumer(AsyncJsonWebsocketConsumer):
    """Public read-only WebSocket consumer with race-free DB replay and deduplication."""

    async def connect(self):
        self._match_id: str | None = None
        self._group_name: str | None = None
        self._group_joined = False
        self._replaying = True
        self._buffer: list[dict] = []
        self._last_sent_seq = 0

        params = parse_qs(self.scope.get("query_string", b"").decode("utf-8", errors="ignore"))
        match_id = (params.get("matchId") or [""])[0].strip()
        raw_since = (params.get("since") or ["0"])[0].strip()

        if not is_valid_match_id(match_id):
            logger.info("WS rejected: invalid matchId=%r", match_id)
            await self.close(code=WS_CLOSE_BAD_REQUEST)
            return

        try:
            since = int(raw_since)
        except (TypeError, ValueError):
            logger.info("WS rejected: non-integer since=%r matchId=%s", raw_since, match_id)
            await self.close(code=WS_CLOSE_BAD_REQUEST)
            return

        if since < 0:
            logger.info("WS rejected: negative since=%d matchId=%s", since, match_id)
            await self.close(code=WS_CLOSE_BAD_REQUEST)
            return

        exists = await self._match_exists(match_id)
        if not exists:
            logger.info("WS rejected: unknown matchId=%s", match_id)
            await self.close(code=WS_CLOSE_NOT_FOUND)
            return

        if self.channel_layer is None:
            logger.error("WS rejected: channel layer not configured for matchId=%s", match_id)
            await self.close(code=WS_CLOSE_SERVER_ERROR)
            return

        self._match_id = match_id
        self._group_name = match_group_name(match_id)
        self._last_sent_seq = since

        # Step 1: Subscribe to live group while `_replaying = True` so any
        # delivery committed during DB replay is safely buffered.
        try:
            await self.channel_layer.group_add(self._group_name, self.channel_name)
            self._group_joined = True
        except Exception:
            logger.exception("WS failed to join group=%s", self._group_name)
            await self.close(code=WS_CLOSE_SERVER_ERROR)
            return

        await self.accept()

        # Step 2: Replay persisted rows from DB in bounded ascending batches,
        # then drain buffered live events without gaps or duplicates.
        try:
            await self._replay_and_drain()
        except Exception:
            logger.exception("WS replay failed for matchId=%s since=%d", match_id, since)
            await self.close(code=WS_CLOSE_SERVER_ERROR)

    async def disconnect(self, close_code):
        self._buffer.clear()
        if self._group_joined and self._group_name and self.channel_layer is not None:
            try:
                await self.channel_layer.group_discard(self._group_name, self.channel_name)
            except Exception:
                logger.exception("WS failed to leave group=%s on disconnect", self._group_name)
            finally:
                self._group_joined = False

    async def receive(self, text_data=None, bytes_data=None):
        """Safely ignore/reject malformed or unsupported client messages."""
        if bytes_data is not None:
            await self.send_json(
                {"type": "error", "detail": "Binary frames are not supported; live feed is read-only."}
            )
            return
        if text_data is not None:
            try:
                content = await self.decode_json(text_data)
            except Exception:
                await self.send_json(
                    {"type": "error", "detail": "Malformed JSON message; live feed is read-only."}
                )
                return
            await self.receive_json(content)

    async def receive_json(self, content, **kwargs):
        """Clients cannot mutate match state over the public WebSocket feed."""
        await self.send_json(
            {"type": "error", "detail": "Unsupported message; live feed is read-only."}
        )

    async def ball_event(self, event):
        """Channels handler for 'ball.event' group broadcasts."""
        payload = event.get("payload")
        if not isinstance(payload, dict):
            return
        seq = payload.get("seq")
        if not isinstance(seq, int):
            return

        if self._replaying:
            self._buffer.append(payload)
            return

        if seq <= self._last_sent_seq:
            return

        # If a live event arrives ahead of an expected sequence (e.g. due to
        # concurrent Redis delivery reordering), back-fill any committed gap
        # from PostgreSQL before forwarding the incoming event.
        if seq > self._last_sent_seq + 1:
            await self._backfill_gap(up_to_seq=seq - 1)

        if seq > self._last_sent_seq:
            await self.send_json(payload)
            self._last_sent_seq = seq

    async def leaderboard_event(self, event):
        """Channels handler for 'leaderboard.event' group broadcasts."""
        payload = event.get("payload")
        if not isinstance(payload, dict):
            return
        await self.send_json(payload)

    async def chat_event(self, event):
        """Channels handler for 'chat.event' group broadcasts."""
        payload = event.get("payload")
        if not isinstance(payload, dict):
            return
        await self.send_json(payload)

    async def commentary_event(self, event):
        """Channels handler for 'commentary.event' group broadcasts."""
        payload = event.get("payload")
        if not isinstance(payload, dict):
            return
        await self.send_json(payload)

    async def _backfill_gap(self, up_to_seq: int):
        """Send persisted deliveries in (_last_sent_seq, up_to_seq] in ascending order."""
        match_payload = None
        while self._last_sent_seq < up_to_seq:
            limit = min(REPLAY_BATCH_SIZE, up_to_seq - self._last_sent_seq)
            rows = await self._fetch_ball_range(
                self._match_id,
                self._last_sent_seq,
                up_to_seq,
                limit,
            )
            if not rows:
                break
            if match_payload is None:
                match_payload = await self._fetch_match_payload(self._match_id)
            for ball_payload in rows:
                row_seq = ball_payload["seq"]
                if row_seq > self._last_sent_seq:
                    await self.send_json(
                        build_ball_ws_message(
                            match_id=self._match_id,
                            ball_payload=ball_payload,
                            match_payload=match_payload,
                        )
                    )
                    self._last_sent_seq = row_seq

    async def _replay_and_drain(self):
        """
        Send all persisted deliveries with seq > _last_sent_seq, then reconcile
        buffered live events before atomically entering normal live mode.
        """
        match_payload = None
        first_batch = True

        while True:
            fetched_match, batch = await self._coalesced_replay_batch(
                self._match_id,
                self._last_sent_seq,
                include_match_payload=first_batch,
            )
            if first_batch:
                match_payload = fetched_match
                first_batch = False

            for ball_payload in batch:
                seq = ball_payload["seq"]
                if seq > self._last_sent_seq:
                    await self.send_json(
                        build_ball_ws_message(
                            match_id=self._match_id,
                            ball_payload=ball_payload,
                            match_payload=match_payload,
                        )
                    )
                    self._last_sent_seq = seq

            if len(batch) < REPLAY_BATCH_SIZE:
                break

        # Reconcile any live events buffered during DB replay. Because there is
        # no `await` between exiting the `while self._buffer:` check and
        # setting `self._replaying = False`, asyncio executes that handoff
        # atomically on the event loop.
        while self._buffer:
            pending = sorted(self._buffer, key=lambda msg: msg["seq"])
            self._buffer.clear()
            for msg in pending:
                seq = msg.get("seq")
                if isinstance(seq, int) and seq > self._last_sent_seq:
                    await self.send_json(msg)
                    self._last_sent_seq = seq

        self._replaying = False

    async def _coalesced_replay_batch(
        self,
        match_id: str,
        since: int,
        *,
        include_match_payload: bool,
    ) -> tuple[dict | None, list[dict]]:
        """Coalesce concurrent identical replay queries into a single DB round-trip."""
        # Skip cross-coroutine coalescing in unit tests where mocks patch instance methods.
        if getattr(settings, "TESTING", False):
            match_payload = (
                await self._fetch_match_payload(match_id) if include_match_payload else None
            )
            batch = await self._fetch_ball_batch(match_id, since, REPLAY_BATCH_SIZE)
            return match_payload, batch

        key = (match_id, since, include_match_payload)
        task = _INFLIGHT_REPLAYS.get(key)
        if task is None:
            task = asyncio.create_task(
                _run_db(
                    self._fetch_replay_snapshot_sync,
                    match_id,
                    since,
                    REPLAY_BATCH_SIZE,
                    include_match_payload,
                )
            )
            _INFLIGHT_REPLAYS[key] = task
            task.add_done_callback(lambda _t, k=key: _INFLIGHT_REPLAYS.pop(k, None))

        return await asyncio.shield(task)

    @staticmethod
    def _fetch_replay_snapshot_sync(
        match_id: str,
        since: int,
        limit: int,
        include_match_payload: bool,
    ) -> tuple[dict | None, list[dict]]:
        match_payload = None
        if include_match_payload:
            match = Match.objects.filter(pk=match_id).first()
            match_payload = build_scoreboard_payload(match) if match is not None else None
        rows = (
            Ball.objects.filter(match_id=match_id, seq__gt=since)
            .order_by("seq")[:limit]
        )
        return match_payload, [serialize_ball_record(ball) for ball in rows]

    async def _match_exists(self, match_id: str) -> bool:
        ttl = _match_cache_ttl()
        now = time.monotonic()
        if ttl > 0:
            expires_at = _MATCH_EXISTS_CACHE.get(match_id)
            if expires_at is not None and now < expires_at:
                return True

        task = _INFLIGHT_EXISTS.get(match_id)
        if task is None:
            task = asyncio.create_task(_run_db(self._match_exists_sync, match_id))
            _INFLIGHT_EXISTS[match_id] = task
            task.add_done_callback(lambda _t, m=match_id: _INFLIGHT_EXISTS.pop(m, None))

        exists = await asyncio.shield(task)
        if exists and ttl > 0:
            if len(_MATCH_EXISTS_CACHE) >= _MATCH_EXISTS_CACHE_MAX_SIZE:
                _MATCH_EXISTS_CACHE.clear()
            _MATCH_EXISTS_CACHE[match_id] = time.monotonic() + ttl
        return exists

    @staticmethod
    def _match_exists_sync(match_id: str) -> bool:
        return Match.objects.filter(pk=match_id).exists()

    @database_sync_to_async
    def _fetch_match_payload(self, match_id: str) -> dict | None:
        match = Match.objects.filter(pk=match_id).first()
        return build_scoreboard_payload(match) if match is not None else None

    @database_sync_to_async
    def _fetch_ball_batch(self, match_id: str, since: int, limit: int) -> list[dict]:
        rows = (
            Ball.objects.filter(match_id=match_id, seq__gt=since)
            .order_by("seq")[:limit]
        )
        return [serialize_ball_record(ball) for ball in rows]

    @database_sync_to_async
    def _fetch_ball_range(
        self,
        match_id: str,
        since: int,
        up_to_seq: int,
        limit: int,
    ) -> list[dict]:
        rows = (
            Ball.objects.filter(match_id=match_id, seq__gt=since, seq__lte=up_to_seq)
            .order_by("seq")[:limit]
        )
        return [serialize_ball_record(ball) for ball in rows]
