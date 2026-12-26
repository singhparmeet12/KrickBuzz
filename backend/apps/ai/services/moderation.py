"""
Google Gemini chat moderation service (official `google-genai` Python SDK).

Isolates prompt engineering, structured output validation, timeout handling,
and fail-closed error behavior outside DRF views.

Fail-closed policy:
- If GEMINI_API_KEY is missing, the provider times out/errors, or the model
  returns malformed JSON that fails schema validation, this service raises
  `ModerationServiceUnavailableError` (mapped to HTTP 503). Unmoderated
  messages are NEVER silently allowed through.
"""

from dataclasses import dataclass
import logging
from typing import Literal

from django.conf import settings
from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, ValidationError as PydanticValidationError

logger = logging.getLogger(__name__)

ModerationDecision = Literal["allowed", "blocked"]
ModerationCategory = Literal[
    "none",
    "harassment",
    "hate_speech",
    "threat",
    "sexual_harassment",
    "severe_abuse",
    "spam",
]

_SYSTEM_INSTRUCTION = (
    "You are a sports chat moderator for Krikbuzz Live, a cricket match centre. "
    "Evaluate each fan message for genuine policy violations ONLY:\n"
    "- hate_speech: slurs, dehumanization, or hatred targeting protected groups\n"
    "- harassment: targeted personal abuse, bullying, or demeaning attacks\n"
    "- threat: threats, doxxing, or encouragement of violence or self-harm\n"
    "- sexual_harassment: unwanted sexual remarks or explicit sexual abuse\n"
    "- severe_abuse: extreme profanity directed at people or severe abusive attacks\n"
    "- spam: scam links, repetitive flooding, or disruptive promotional spam\n\n"
    "IMPORTANT: ALLOW harmless cricket banter, passionate reactions, criticism of "
    "team selection/shots/umpires, friendly rivalry, mild sports trash talk, and "
    "ordinary disagreement. Only block messages that clearly violate the rules above. "
    "If allowed, set decision='allowed' and reason_category='none'. "
    "If blocked, set decision='blocked' and pick the single best matching category."
)


class _ModerationSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ModerationDecision
    reason_category: ModerationCategory


class ModerationServiceUnavailableError(RuntimeError):
    """Raised when Gemini moderation cannot safely produce a valid decision."""


@dataclass(frozen=True)
class ModerationResult:
    """Validated moderation decision returned to the chat service."""

    decision: ModerationDecision
    reason_category: ModerationCategory
    model_name: str


def _create_genai_client(api_key: str, timeout_ms: int):
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms, api_version="v1beta"),
    )


def moderate_chat_message(
    text: str,
    *,
    client=None,
) -> ModerationResult:
    """
    Evaluate a normalized chat message with Gemini and return a validated decision.

    Raises ModerationServiceUnavailableError on missing API key, network/API
    failure, timeout, or malformed/invalid model response. Never leaks prompts,
    API keys, or raw provider exceptions to callers.
    """
    model_name = getattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    timeout_ms = max(int(getattr(settings, "GEMINI_TIMEOUT_MS", 15000)), 10000)

    if client is None:
        api_key = getattr(settings, "GEMINI_API_KEY", "").strip()
        if not api_key:
            logger.error("Gemini moderation unavailable: GEMINI_API_KEY is not configured.")
            raise ModerationServiceUnavailableError("Moderation service unavailable.")
        try:
            client = _create_genai_client(api_key=api_key, timeout_ms=timeout_ms)
        except Exception:
            logger.exception("Failed to initialize Gemini client for moderation.")
            raise ModerationServiceUnavailableError("Moderation service unavailable.")

    try:
        response = client.models.generate_content(
            model=model_name,
            contents=f"Evaluate this cricket fan chat message:\n{text}",
            config=types.GenerateContentConfig(
                system_instruction=_SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_json_schema=_ModerationSchema.model_json_schema(),
            ),
        )
    except Exception as exc:
        status_code = getattr(exc, "code", None)
        reason = getattr(exc, "message", "") or ""
        if "AIza" in str(reason) or "AQ." in str(reason):
            reason = "redacted"
        logger.error(
            "Gemini moderation request failed | error=%s status=%s detail=%s",
            type(exc).__name__,
            status_code,
            str(reason)[:160],
        )
        raise ModerationServiceUnavailableError("Moderation service unavailable.")

    raw_text = getattr(response, "text", None)
    if not isinstance(raw_text, str) or not raw_text.strip():
        logger.error("Gemini moderation returned an empty or non-text response.")
        raise ModerationServiceUnavailableError("Moderation service unavailable.")

    try:
        parsed = _ModerationSchema.model_validate_json(raw_text)
    except PydanticValidationError:
        logger.error("Gemini moderation returned JSON that failed schema validation.")
        raise ModerationServiceUnavailableError("Moderation service unavailable.")

    # Consistency check: blocked decisions must carry a violation category.
    if parsed.decision == "blocked" and parsed.reason_category == "none":
        logger.error("Gemini moderation returned inconsistent blocked/none decision.")
        raise ModerationServiceUnavailableError("Moderation service unavailable.")

    normalized_category: ModerationCategory = (
        "none" if parsed.decision == "allowed" else parsed.reason_category
    )
    return ModerationResult(
        decision=parsed.decision,
        reason_category=normalized_category,
        model_name=model_name,
    )
