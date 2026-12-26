"""
Django Channels broadcaster isolated from the cricket scoring engine.

Invoked strictly from `transaction.on_commit(...)` hooks via `on_persisted` so
rolled-back deliveries are never published and broadcast failures never abort
or corrupt persisted match data.
"""

import logging
import re

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from .services import DeliveryEvent

logger = logging.getLogger(__name__)

MATCH_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def is_valid_match_id(match_id: str) -> bool:
    """Validate match ID format for both DB lookup and Channels group naming."""
    return bool(match_id and MATCH_ID_RE.match(match_id))


def match_group_name(match_id: str) -> str:
    """Predictable Channels group name for a match's realtime feed."""
    if not is_valid_match_id(match_id):
        raise ValueError(f"Invalid matchId for channel group: {match_id!r}")
    return f"match_{match_id}"


def publish_commentary_event(
    match_id: str,
    seq: int,
    text: str,
    created_at_iso: str,
    *,
    source: str = "ai",
) -> bool:
    """
    Publish persisted GENERATED or FALLBACK ball commentary to the match group.

    Returns True when sent, False otherwise. Never raises so Redis outages
    cannot affect persisted commentary records.
    """
    channel_layer = get_channel_layer()
    if channel_layer is None:
        logger.warning(
            "Channel layer unavailable; skipped commentary broadcast for match=%s seq=%d",
            match_id,
            seq,
        )
        return False

    payload = {
        "type": "commentary",
        "matchId": match_id,
        "seq": seq,
        "text": text,
        "createdAt": created_at_iso,
        "source": source,
    }
    try:
        group = match_group_name(match_id)
        async_to_sync(channel_layer.group_send)(
            group,
            {
                "type": "commentary.event",
                "payload": payload,
            },
        )
        return True
    except Exception:
        logger.exception(
            "Failed to publish commentary WS event for match=%s seq=%d.",
            match_id,
            seq,
        )
        return False


def _enqueue_commentary_after_delivery(event: DeliveryEvent) -> None:
    """
    Enqueue a PENDING commentary job strictly after Ball commit.
    Performs only a lightweight DB insert — never calls Gemini inline.
    """
    from apps.ai.services.commentary import enqueue_commentary_job
    from apps.matches.models import Ball

    try:
        ball_id = (
            Ball.objects.filter(match_id=event.match_id, seq=event.seq)
            .values_list("id", flat=True)
            .first()
        )
        if ball_id is not None:
            enqueue_commentary_job(ball_id)
    except Exception:
        logger.exception(
            "Failed to enqueue async commentary for match=%s seq=%d.",
            event.match_id,
            event.seq,
        )


def publish_chat_event(match_id: str, message_payload: dict) -> bool:
    """
    Publish an accepted, committed chat message to the match's Channels group.

    Returns True when sent, False otherwise. Never raises so Redis outages
    cannot roll back a successfully persisted chat message.
    """
    channel_layer = get_channel_layer()
    if channel_layer is None:
        logger.warning(
            "Channel layer unavailable; skipped chat broadcast for match=%s",
            match_id,
        )
        return False

    payload = {
        "type": "chat",
        "matchId": match_id,
        "message": message_payload,
    }
    try:
        group = match_group_name(match_id)
        async_to_sync(channel_layer.group_send)(
            group,
            {
                "type": "chat.event",
                "payload": payload,
            },
        )
        return True
    except Exception:
        logger.exception(
            "Failed to publish chat WS event for match=%s (message remains persisted in DB).",
            match_id,
        )
        return False


def publish_leaderboard_event(
    match_id: str,
    rankings: list[dict],
    *,
    innings: int | None = None,
    over: int | None = None,
    actual_runs: int | None = None,
    actual_bucket: str | None = None,
) -> bool:
    """
    Publish a committed leaderboard update to the match's Channels group.

    Returns True when sent, False otherwise. Never raises so Redis outages
    cannot affect persisted cricket or prediction records.
    """
    channel_layer = get_channel_layer()
    if channel_layer is None:
        logger.warning(
            "Channel layer unavailable; skipped leaderboard broadcast for match=%s",
            match_id,
        )
        return False

    payload: dict = {
        "type": "leaderboard",
        "matchId": match_id,
        "rankings": rankings,
    }
    if innings is not None:
        payload["innings"] = innings
    if over is not None:
        payload["over"] = over
    if actual_runs is not None:
        payload["actualRuns"] = actual_runs
    if actual_bucket is not None:
        payload["actualBucket"] = actual_bucket

    try:
        group = match_group_name(match_id)
        async_to_sync(channel_layer.group_send)(
            group,
            {
                "type": "leaderboard.event",
                "payload": payload,
            },
        )
        return True
    except Exception:
        logger.exception(
            "Failed to publish leaderboard WS event for match=%s.",
            match_id,
        )
        return False


def _process_predictions_after_delivery(event: DeliveryEvent) -> None:
    """
    Lock predictions when an over starts and idempotently score completed overs,
    broadcasting leaderboard updates strictly after the scoring transaction commits.
    """
    from apps.predictions.services import (
        lock_predictions_for_over,
        score_completed_over,
    )

    ball = event.ball_payload
    innings = ball["innings"]
    over_number = ball["overNumber"]

    try:
        lock_predictions_for_over(event.match_id, innings, over_number)
        if ball["isLegal"] and ball["ballNumber"] == 6:
            scored = score_completed_over(event.match_id, innings, over_number)
            if scored is not None:
                publish_leaderboard_event(
                    match_id=event.match_id,
                    rankings=scored["rankings"],
                    innings=scored["innings"],
                    over=scored["over"],
                    actual_runs=scored["actualRuns"],
                    actual_bucket=scored["actualBucket"],
                )
    except Exception:
        logger.exception(
            "Post-delivery prediction processing failed for match=%s seq=%d.",
            event.match_id,
            event.seq,
        )


def publish_delivery_event(event: DeliveryEvent) -> bool:
    """
    Publish a committed DeliveryEvent to the match's Channels group, then
    trigger post-commit prediction locking and idempotent over scoring.

    Returns True when the ball WS event was sent, False otherwise. Never raises,
    so persistence and simulator loops remain resilient during Redis outages.
    """
    sent = False
    channel_layer = get_channel_layer()
    if channel_layer is None:
        logger.warning(
            "Channel layer unavailable; skipped WS broadcast for match=%s seq=%d",
            event.match_id,
            event.seq,
        )
    else:
        try:
            group = match_group_name(event.match_id)
            async_to_sync(channel_layer.group_send)(
                group,
                {
                    "type": "ball.event",
                    "payload": event.to_ws_message(),
                },
            )
            sent = True
        except Exception:
            logger.exception(
                "Failed to publish WS event for match=%s seq=%d (delivery remains persisted in DB).",
                event.match_id,
                event.seq,
            )

    _enqueue_commentary_after_delivery(event)
    _process_predictions_after_delivery(event)
    return sent
