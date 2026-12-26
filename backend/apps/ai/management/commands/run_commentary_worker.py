"""
Background worker command for asynchronous Gemini ball commentary generation.

Reads PENDING `AICommentary` rows persisted in PostgreSQL, invokes Gemini with
bounded retries outside DB locks, saves either GENERATED (AI) or FALLBACK
(deterministic) text, and broadcasts completed commentary over `/ws`.

Usage:
    python manage.py run_commentary_worker
    python manage.py run_commentary_worker --once --batch-size 20
"""

import logging
import signal
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.ai.services.commentary import process_pending_commentary_batch

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Process pending async Gemini ball commentary jobs from PostgreSQL."

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._stop_requested = False

    def add_arguments(self, parser):
        parser.add_argument(
            "--poll-seconds",
            type=float,
            default=settings.COMMENTARY_WORKER_POLL_SECONDS,
            help="Idle sleep interval between queue polls.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=10,
            help="Maximum pending jobs processed per poll cycle.",
        )
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process a single batch and exit (useful for tests/smoke runs).",
        )

    def _handle_shutdown(self, signum, _frame):
        logger.info("Shutdown signal (%s) received; stopping commentary worker.", signum)
        self._stop_requested = True

    def handle(self, *args, **options):
        poll_seconds: float = max(float(options["poll_seconds"]), 0.1)
        batch_size: int = max(int(options["batch_size"]), 1)
        run_once: bool = bool(options["once"])

        try:
            signal.signal(signal.SIGTERM, self._handle_shutdown)
            signal.signal(signal.SIGINT, self._handle_shutdown)
        except ValueError:
            pass

        logger.info(
            "Commentary worker started | poll=%.2fs batch_size=%d once=%s",
            poll_seconds,
            batch_size,
            run_once,
        )

        total_processed = 0
        while not self._stop_requested:
            try:
                count = process_pending_commentary_batch(limit=batch_size)
                total_processed += count
                if count > 0:
                    logger.info("Processed %d commentary job(s).", count)
            except Exception:
                logger.exception("Unexpected commentary worker error; continuing after backoff.")
                count = 0

            if run_once:
                break

            if count == 0:
                deadline = time.monotonic() + poll_seconds
                while not self._stop_requested and time.monotonic() < deadline:
                    time.sleep(min(0.1, max(deadline - time.monotonic(), 0.0)))

        logger.info("Commentary worker stopped | total_processed=%d", total_processed)
