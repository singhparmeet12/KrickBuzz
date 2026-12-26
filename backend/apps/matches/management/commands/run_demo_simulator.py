"""
Continuous background ball simulator worker.

Usage:
    python manage.py run_demo_simulator
    python manage.py run_demo_simulator --match-id demo --interval 2.5
    python manage.py run_demo_simulator --loop   # For 24/7 public demo deployment

Runs completely independently of browser activity. Uses a Redis distributed
leader lock (with atomic Lua renew/release) when REDIS_URL is configured.
In production (DJANGO_DEBUG=false), REDIS_URL is strictly required.
"""

import logging
import signal
import time

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
import redis

from apps.matches.models import Match
from apps.matches.realtime import publish_delivery_event
from apps.matches.services import (
    DeliveryEvent,
    LocalDevNoOpLock,
    MatchStateError,
    RedisLeaderLock,
    record_delivery,
    reset_demo_match_for_new_loop,
    transition_to_second_innings,
)

logger = logging.getLogger(__name__)


def _build_leader_lock(match_id: str, ttl_seconds: int):
    lock_key = f"krikbuzz:simulator:leader:{match_id}"
    redis_url = getattr(settings, "REDIS_URL", "").strip()
    if redis_url:
        client = redis.from_url(redis_url, decode_responses=True, socket_timeout=5)
        return RedisLeaderLock(client, lock_key, ttl_seconds=ttl_seconds)

    if not settings.DEBUG:
        raise CommandError(
            "REDIS_URL must be configured when running run_demo_simulator in production "
            "(DJANGO_DEBUG=false) to guarantee single-leader execution."
        )
    return LocalDevNoOpLock(lock_key)


class Command(BaseCommand):
    help = "Continuously generate and persist cricket deliveries for the demo match."

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._stop_requested = False

    def add_arguments(self, parser):
        parser.add_argument(
            "--match-id",
            type=str,
            default=settings.SIMULATOR_MATCH_ID,
            help="Target match ID to simulate (default: demo).",
        )
        parser.add_argument(
            "--interval",
            type=float,
            default=settings.SIMULATOR_INTERVAL_SECONDS,
            help="Seconds between deliveries (must be > 0 and <= 3.0 recommended).",
        )
        parser.add_argument(
            "--innings-break-seconds",
            type=float,
            default=5.0,
            help="Seconds to pause during INNINGS_BREAK before starting the 2nd innings.",
        )
        parser.add_argument(
            "--max-balls",
            type=int,
            default=None,
            help="Optional cap on deliveries generated in this run (useful for tests/smoke runs).",
        )
        parser.add_argument(
            "--loop",
            action="store_true",
            help=(
                "Explicitly restart a COMPLETED match into a fresh game while preserving "
                "monotonic seq numbers (for always-on public demo hosting)."
            ),
        )
        parser.add_argument(
            "--wait-for-lock",
            action="store_true",
            help=(
                "Wait and retry acquiring the Redis leader lock during rolling deploys "
                "instead of exiting immediately when an outgoing instance still holds it."
            ),
        )

    def _handle_shutdown(self, signum, _frame):
        logger.info("Shutdown signal (%s) received; stopping simulator gracefully.", signum)
        self._stop_requested = True

    def _sleep_interruptible(self, seconds: float):
        deadline = time.monotonic() + max(seconds, 0.0)
        while not self._stop_requested and time.monotonic() < deadline:
            time.sleep(min(0.1, max(deadline - time.monotonic(), 0.0)))

    def _default_on_persisted(self, event: DeliveryEvent):
        """
        Post-commit event hook: logs the persisted delivery and publishes it
        to the Django Channels match group without failing persistence if
        Redis/Channels is temporarily unavailable.
        """
        ball = event.ball_payload
        published = publish_delivery_event(event)
        logger.info(
            "Ball persisted | match=%s seq=%d inn=%d ov=%d.%d total=%d extra=%s wicket=%s status=%s ws_published=%s",
            event.match_id,
            event.seq,
            ball["innings"],
            ball["overNumber"],
            ball["ballNumber"],
            ball["totalRuns"],
            ball["extraType"],
            ball["isWicket"],
            event.match_status,
            published,
        )

    def handle(self, *args, **options):
        match_id: str = options["match_id"].strip()
        interval: float = float(options["interval"])
        innings_break_seconds: float = float(options["innings_break_seconds"])
        max_balls: int | None = options["max_balls"]
        auto_loop: bool = bool(options["loop"])
        wait_for_lock: bool = bool(options["wait_for_lock"])

        if interval < 0:
            raise CommandError("--interval must be >= 0.")
        if max_balls is not None and max_balls < 1:
            raise CommandError("--max-balls must be >= 1.")

        try:
            signal.signal(signal.SIGTERM, self._handle_shutdown)
            signal.signal(signal.SIGINT, self._handle_shutdown)
        except ValueError:
            # Running outside main thread (e.g. inside Django TestCase).
            pass

        # Ensure the demo match exists without ever resetting an existing score.
        if match_id == "demo" and not Match.objects.filter(pk="demo").exists():
            call_command("seed_demo_match", stdout=self.stdout)

        lock_ttl = max(int(interval * 4) + 10, 15)
        lock = _build_leader_lock(match_id, ttl_seconds=lock_ttl)

        acquired = lock.acquire()
        while not acquired and wait_for_lock and not self._stop_requested:
            logger.info(
                "Leader lock for '%s' currently held by another instance; retrying in 3s.",
                match_id,
            )
            self._sleep_interruptible(3.0)
            if self._stop_requested:
                break
            acquired = lock.acquire()

        if not acquired:
            logger.info("Another simulator instance already holds the leader lock for '%s'. Exiting.", match_id)
            self.stdout.write(
                f"Simulator skipped: leader lock already held for match '{match_id}'."
            )
            return

        balls_generated = 0
        logger.info(
            "Simulator started | match=%s interval=%.2fs loop=%s",
            match_id,
            interval,
            auto_loop,
        )

        try:
            while not self._stop_requested:
                if max_balls is not None and balls_generated >= max_balls:
                    logger.info("Reached --max-balls=%d; exiting.", max_balls)
                    break

                if not lock.renew():
                    logger.error("Lost leader lock for '%s'; stopping to prevent duplicate simulation.", match_id)
                    break

                try:
                    match = Match.objects.get(pk=match_id)

                    if match.status == Match.Status.INNINGS_BREAK:
                        logger.info("Innings break on '%s'; waiting %.1fs before 2nd innings.", match_id, innings_break_seconds)
                        self._sleep_interruptible(innings_break_seconds)
                        if self._stop_requested:
                            break
                        transition_to_second_innings(match_id)
                        logger.info("Started 2nd innings for match '%s'.", match_id)
                        continue

                    if match.status == Match.Status.COMPLETED:
                        if auto_loop:
                            logger.info(
                                "Match '%s' completed (%s). --loop enabled; restarting new match with seq=%d.",
                                match_id,
                                match.result_summary,
                                match.last_seq,
                            )
                            self._sleep_interruptible(innings_break_seconds)
                            if self._stop_requested:
                                break
                            reset_demo_match_for_new_loop(match_id)
                            continue
                        logger.info(
                            "Match '%s' completed (%s). Stopping simulator.",
                            match_id,
                            match.result_summary,
                        )
                        break

                    if match.status != Match.Status.LIVE:
                        logger.info("Match '%s' status is %s; stopping simulator.", match_id, match.status)
                        break

                    record_delivery(
                        match_id,
                        on_persisted=self._default_on_persisted,
                    )
                    balls_generated += 1
                    self._sleep_interruptible(interval)

                except Match.DoesNotExist:
                    logger.error("Match '%s' not found; stopping simulator.", match_id)
                    break
                except MatchStateError as exc:
                    logger.warning("Skipping tick due to match state: %s", exc)
                    self._sleep_interruptible(min(interval, 1.0))
                except Exception:
                    logger.exception("Unexpected simulator error for '%s'; retrying after backoff.", match_id)
                    self._sleep_interruptible(max(interval, 1.0))
        finally:
            lock.release()
            logger.info("Simulator stopped | match=%s balls_generated=%d", match_id, balls_generated)
