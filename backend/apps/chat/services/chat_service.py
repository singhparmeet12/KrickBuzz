"""Chat domain service: normalization, rate limiting, moderation, and persistence."""

import logging
import re

from django.conf import settings
from django.db import transaction

from apps.ai.services.moderation import (
    ModerationServiceUnavailableError,
    moderate_chat_message,
)
from apps.chat.models import ChatMessage
from apps.matches.models import Match
from apps.matches.realtime import publish_chat_event

from .rate_limit import RateLimiterUnavailableError, get_chat_rate_limiter

logger = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"\s+")


class ChatError(Exception):
    """Base domain error for fan chat."""


class ChatMatchNotFoundError(ChatError):
    """Raised when the target match does not exist."""


class ChatValidationError(ChatError):
    """Raised when message text fails normalization or length validation."""


class ChatRateLimitExceededError(ChatError):
    """Raised when a user exceeds the 5-messages-per-10s rate limit."""

    def __init__(self, retry_after_seconds: int):
        self.retry_after_seconds = retry_after_seconds
        super().__init__(
            f"Rate limit exceeded. Try again in {retry_after_seconds} seconds."
        )


class ChatModerationRejectedError(ChatError):
    """Raised when Gemini blocks a message (mapped to HTTP 422)."""

    def __init__(self, category: str):
        self.category = category
        super().__init__("Your message violates the chat guidelines.")


class ChatServiceUnavailableError(ChatError):
    """Raised when moderation or distributed rate limiting is unavailable (HTTP 503)."""


def normalize_chat_text(raw_text: str) -> str:
    """Collapse repeated whitespace and enforce non-empty + max length constraints."""
    if not isinstance(raw_text, str):
        raise ChatValidationError("Message text must be a string.")

    cleaned = _WHITESPACE_RE.sub(" ", raw_text).strip()
    if not cleaned:
        raise ChatValidationError("Message text cannot be empty.")

    max_len = int(getattr(settings, "CHAT_MAX_LENGTH", 500))
    if len(cleaned) > max_len:
        raise ChatValidationError(f"Message text cannot exceed {max_len} characters.")

    return cleaned


def serialize_chat_ws_message(message: ChatMessage) -> dict:
    """Shape of the inner `message` object for WebSocket `chat` events."""
    return {
        "id": str(message.id),
        "displayName": message.user.name,
        "text": message.text,
        "createdAt": message.created_at.isoformat(),
    }


def post_chat_message(
    *,
    user,
    match_id: str,
    raw_text: str,
    rate_limiter=None,
    moderation_fn=None,
) -> ChatMessage:
    """
    Validate, rate-limit, moderate, persist, and broadcast a fan chat message.

    Order guarantees:
    1. Match exists and message text is valid.
    2. Atomic rate-limit slot reserved for `user.id` (5 per 10 seconds).
    3. Gemini moderation evaluates text (fail-closed: 503 on outage/malformed).
       - Blocked (422) or unavailable (503) releases the rate-limit slot and
         never persists or broadcasts the message.
    4. Approved message commits to PostgreSQL.
    5. `transaction.on_commit(...)` broadcasts WebSocket `chat` event; Redis
       publish errors never roll back the persisted message.
    """
    if not Match.objects.filter(pk=match_id).exists():
        raise ChatMatchNotFoundError(f"Match '{match_id}' not found.")

    clean_text = normalize_chat_text(raw_text)

    try:
        limiter = rate_limiter if rate_limiter is not None else get_chat_rate_limiter()
        rl_result = limiter.check_and_reserve(str(user.id))
    except RateLimiterUnavailableError as exc:
        raise ChatServiceUnavailableError(
            "Chat service is temporarily unavailable. Please try again shortly."
        ) from exc

    if not rl_result.allowed:
        raise ChatRateLimitExceededError(rl_result.retry_after_seconds)

    moderator = moderation_fn if moderation_fn is not None else moderate_chat_message
    try:
        decision = moderator(clean_text)
    except ModerationServiceUnavailableError as exc:
        limiter.release(str(user.id), rl_result.token)
        raise ChatServiceUnavailableError(
            "Chat moderation service is temporarily unavailable. Please try again shortly."
        ) from exc
    except Exception as exc:
        limiter.release(str(user.id), rl_result.token)
        logger.exception("Unexpected error during chat moderation.")
        raise ChatServiceUnavailableError(
            "Chat moderation service is temporarily unavailable. Please try again shortly."
        ) from exc

    if decision.decision == "blocked":
        limiter.release(str(user.id), rl_result.token)
        logger.info(
            "Chat message blocked | match=%s user=%s category=%s",
            match_id,
            user.id,
            decision.reason_category,
        )
        raise ChatModerationRejectedError(decision.reason_category)

    try:
        with transaction.atomic():
            message = ChatMessage.objects.create(
                user=user,
                match_id=match_id,
                text=clean_text,
                moderation_status=ChatMessage.ModerationStatus.APPROVED,
            )
            ws_message = serialize_chat_ws_message(message)
            transaction.on_commit(lambda: publish_chat_event(match_id, ws_message))
    except Exception:
        limiter.release(str(user.id), rl_result.token)
        raise

    return message


def list_chat_messages(match_id: str, *, limit: int = 50) -> list[ChatMessage]:
    """
    Return the latest `limit` accepted messages for a match, ordered oldest->newest
    within the returned page so chat UIs render chronologically.
    """
    rows = list(
        ChatMessage.objects.select_related("user")
        .filter(
            match_id=match_id,
            moderation_status__in=(
                ChatMessage.ModerationStatus.APPROVED,
                ChatMessage.ModerationStatus.FALLBACK_APPROVED,
            ),
        )
        .order_by("-created_at", "-id")[:limit]
    )
    rows.reverse()
    return rows
