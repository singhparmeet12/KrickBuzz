"""
AI service package for Krikbuzz Live (Google Gemini via official Python SDK).

Phase 6: moderation.py
Phase 7: commentary.py, ask_the_match.py

All AI calls remain isolated in this package and must never block the live
delivery broadcasting pipeline.
"""

from .ask_the_match import (
    AskError,
    AskMatchNotFoundError,
    AskServiceUnavailableError,
    AskValidationError,
    ask_the_match,
    build_match_context,
    normalize_question,
)
from .commentary import (
    build_fallback_commentary,
    enqueue_commentary_job,
    process_commentary_job,
    process_pending_commentary_batch,
)
from .moderation import (
    ModerationResult,
    ModerationServiceUnavailableError,
    moderate_chat_message,
)

__all__ = [
    "AskError",
    "AskMatchNotFoundError",
    "AskServiceUnavailableError",
    "AskValidationError",
    "ModerationResult",
    "ModerationServiceUnavailableError",
    "ask_the_match",
    "build_fallback_commentary",
    "build_match_context",
    "enqueue_commentary_job",
    "moderate_chat_message",
    "normalize_question",
    "process_commentary_job",
    "process_pending_commentary_batch",
]
