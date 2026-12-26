"""
Asynchronous Gemini ball-by-ball commentary service.

Architecture:
- `record_delivery()` NEVER calls Gemini synchronously.
- After a Ball commits, `enqueue_commentary_job(ball_id)` idempotently inserts
  a PENDING `AICommentary` row (OneToOneField guarantees <= 1 per ball).
- The standalone worker (`manage.py run_commentary_worker`) claims pending
  rows, calls Gemini outside the DB lock, retries transient failures up to
  `COMMENTARY_MAX_RETRIES`, and broadcasts committed results over `/ws`.
- If retries exhaust and fallback is enabled, a deterministic template is
  stored with `status='FALLBACK'` and `model_name='deterministic-fallback'`
  so fallback text is NEVER misrepresented as AI-generated.
"""

import json
import logging
import time

from django.conf import settings
from django.db import transaction
from google import genai
from google.genai import types

from apps.matches.models import AICommentary, Ball

logger = logging.getLogger(__name__)

_COMMENTARY_SYSTEM_INSTRUCTION = (
    "You are a concise, natural cricket broadcaster for Krikbuzz Live. "
    "Write EXACTLY ONE short sentence (under 25 words) describing the single "
    "supplied delivery.\n"
    "STRICT RULES:\n"
    "- Use ONLY the supplied JSON facts. Do NOT invent career stats, "
    "milestones, fielding locations not given, weather, or crowd details.\n"
    "- Do NOT exaggerate dot balls or singles; match energy to the outcome "
    "(calm for dots/singles, crisp for extras, excited for fours/sixes/wickets).\n"
    "- Vary phrasing naturally and avoid repetitive clichés.\n"
    "- Return plain commentary text only (no quotes, no markdown, no prefixes)."
)


def _create_genai_client(api_key: str, timeout_ms: int):
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms, api_version="v1beta"),
    )


def _build_ball_context(ball: Ball) -> dict:
    match = ball.match
    return {
        "battingTeam": match.batting_team,
        "bowlingTeam": match.bowling_team,
        "innings": ball.innings,
        "overBall": f"{ball.over_number}.{ball.ball_number}",
        "striker": ball.striker,
        "nonStriker": ball.non_striker,
        "bowler": ball.bowler,
        "batterRuns": ball.batter_runs,
        "extraRuns": ball.extra_runs,
        "totalRuns": ball.total_runs,
        "extraType": ball.extra_type,
        "isLegal": ball.is_legal,
        "isWicket": ball.is_wicket,
        "dismissalType": ball.dismissal_type,
        "scoreboard": {
            "runs": match.total_runs,
            "wickets": match.total_wickets,
            "overs": match.overs_display,
            "targetRuns": match.target_runs,
        },
    }


def build_fallback_commentary(ball: Ball) -> str:
    """Deterministic factual fallback commentary derived strictly from Ball fields."""
    label = f"{ball.over_number}.{ball.ball_number}"
    if ball.is_wicket:
        dismissal = (ball.dismissal_type or "out").replace("_", " ").lower()
        return f"Wicket on {label}! {ball.striker} is {dismissal}, bowler {ball.bowler} strikes."
    if ball.extra_type == Ball.ExtraType.WIDE:
        return f"Wide from {ball.bowler} on {label}, {ball.extra_runs} extra run(s) added."
    if ball.extra_type == Ball.ExtraType.NO_BALL:
        if ball.batter_runs > 0:
            return f"No-ball from {ball.bowler} on {label}; {ball.striker} scores {ball.batter_runs} ({ball.total_runs} total)."
        return f"No-ball from {ball.bowler} on {label}, {ball.extra_runs} extra run added."
    if ball.extra_type == Ball.ExtraType.BYE:
        return f"Bye on {label}: {ball.extra_runs} extra run(s) taken off {ball.bowler}."
    if ball.extra_type == Ball.ExtraType.LEG_BYE:
        return f"Leg bye on {label}: {ball.extra_runs} extra run(s) taken off {ball.bowler}."
    if ball.batter_runs == 6:
        return f"SIX on {label}! {ball.striker} clears the rope off {ball.bowler}."
    if ball.batter_runs == 4:
        return f"FOUR on {label}! {ball.striker} finds the boundary off {ball.bowler}."
    if ball.batter_runs == 0:
        return f"Dot ball on {label} from {ball.bowler} to {ball.striker}."
    run_word = "run" if ball.batter_runs == 1 else "runs"
    return f"{ball.striker} picks up {ball.batter_runs} {run_word} off {ball.bowler} on {label}."


def _generate_with_gemini(context: dict, *, client=None) -> tuple[str, str]:
    """Call Gemini to produce one short grounded commentary sentence."""
    model_name = getattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    timeout_ms = max(int(getattr(settings, "GEMINI_TIMEOUT_MS", 15000)), 10000)

    if client is None:
        api_key = getattr(settings, "GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        client = _create_genai_client(api_key=api_key, timeout_ms=timeout_ms)

    response = client.models.generate_content(
        model=model_name,
        contents=json.dumps(context, separators=(",", ":")),
        config=types.GenerateContentConfig(
            system_instruction=_COMMENTARY_SYSTEM_INSTRUCTION,
            max_output_tokens=120,
        ),
    )
    text = (getattr(response, "text", None) or "").strip()
    if not text:
        raise RuntimeError("Gemini returned empty commentary text.")
    return text.strip('"').strip(), model_name


def enqueue_commentary_job(ball_id) -> AICommentary | None:
    """
    Idempotently enqueue a PENDING commentary job for a persisted Ball.

    Performs a single DB get_or_create only — never calls Gemini or blocks
    delivery broadcasting.
    """
    try:
        commentary, _ = AICommentary.objects.get_or_create(
            ball_id=ball_id,
            defaults={"status": AICommentary.Status.PENDING},
        )
        return commentary
    except Exception:
        logger.exception("Failed to enqueue commentary job for ball_id=%s", ball_id)
        return None


def _broadcast_commentary(ball: Ball, commentary: AICommentary) -> None:
    """Publish only GENERATED or FALLBACK persisted commentary to WebSocket."""
    if commentary.status not in (
        AICommentary.Status.GENERATED,
        AICommentary.Status.FALLBACK,
    ):
        return
    from apps.matches.realtime import publish_commentary_event

    source = "ai" if commentary.status == AICommentary.Status.GENERATED else "fallback"
    publish_commentary_event(
        match_id=ball.match_id,
        seq=ball.seq,
        text=commentary.text,
        created_at_iso=commentary.updated_at.isoformat(),
        source=source,
    )


def _classify_gemini_error(exc: Exception) -> tuple[bool, bool, str]:
    """
    Classify a Gemini exception into (is_rate_limited, is_non_retryable, safe_name).

    Rate limits (429 / RESOURCE_EXHAUSTED) and non-transient client errors
    (400/401/403/404) should NOT burn immediate per-ball retries, because
    retrying wastes free-tier RPM quota needed by live Chat Moderation and
    Ask the Match.
    """
    status_code = getattr(exc, "code", None)
    status_label = str(getattr(exc, "status", "") or "")
    message_text = str(getattr(exc, "message", "") or "")
    combined = f"{status_code} {status_label} {message_text}".upper()

    is_rate_limited = (
        status_code == 429
        or "RESOURCE_EXHAUSTED" in combined
        or "RATE LIMIT" in combined
        or "RATE_LIMIT" in combined
        or "QUOTA" in combined
    )
    is_non_retryable = status_code in (400, 401, 403, 404)
    return is_rate_limited, is_non_retryable, type(exc).__name__[:255]


def _parse_rate_limit_cooldown_seconds(exc: Exception, default_cooldown: float) -> float:
    """Use a longer cooldown when Google reports a daily free-tier quota limit."""
    combined = f"{getattr(exc, 'message', '') or ''} {exc}".lower()
    if "per day" in combined or "perday" in combined:
        return max(default_cooldown, 3600.0)
    return default_cooldown


def process_commentary_job(
    ball_id,
    *,
    client=None,
    allow_fallback: bool | None = None,
    max_retries: int | None = None,
    skip_ai: bool = False,
    skip_reason: str = "Paced",
    on_rate_limit=None,
) -> AICommentary | None:
    """
    Process one commentary job safely with duplicate protection and bounded retries.

    Never holds a database lock during the Gemini network call.
    When `skip_ai=True`, immediately persists a clearly labeled fallback (or
    leaves FAILED if fallback disabled) without calling Gemini so the live feed
    never lags during rate-limit cooldowns or RPM pacing.
    """
    retries_cap = (
        int(max_retries)
        if max_retries is not None
        else int(getattr(settings, "COMMENTARY_MAX_RETRIES", 3))
    )
    use_fallback = (
        bool(allow_fallback)
        if allow_fallback is not None
        else bool(getattr(settings, "COMMENTARY_ALLOW_FALLBACK", True))
    )

    ball = Ball.objects.select_related("match").filter(pk=ball_id).first()
    if ball is None:
        return None

    # Step 1: Ensure row exists and check terminal state without holding lock across network call.
    commentary, _ = AICommentary.objects.get_or_create(
        ball=ball,
        defaults={"status": AICommentary.Status.PENDING},
    )
    if commentary.status in (AICommentary.Status.GENERATED, AICommentary.Status.FALLBACK):
        return commentary
    if commentary.status == AICommentary.Status.FAILED and commentary.retry_count >= retries_cap:
        return commentary

    # Step 2: Call Gemini outside any DB transaction/lock (unless paced/cooling down).
    generated_text: str | None = None
    model_name = ""
    error_note = ""
    fast_fallback = False

    if skip_ai:
        error_note = skip_reason[:255]
        fast_fallback = True
    else:
        context = _build_ball_context(ball)
        try:
            generated_text, model_name = _generate_with_gemini(context, client=client)
        except Exception as exc:
            is_rate_limited, is_non_retryable, error_name = _classify_gemini_error(exc)
            # Store only safe error summary (never API keys or prompts).
            status_code = getattr(exc, "code", None)
            reason = getattr(exc, "message", "") or ""
            if "AIza" in str(reason) or "AQ." in str(reason):
                reason = "redacted"
            error_note = error_name
            fast_fallback = is_rate_limited or is_non_retryable
            logger.warning(
                "Gemini commentary attempt failed | match=%s seq=%d error=%s status=%s rate_limited=%s detail=%s",
                ball.match_id,
                ball.seq,
                error_note,
                status_code,
                is_rate_limited,
                str(reason)[:160],
            )
            if is_rate_limited and on_rate_limit is not None:
                on_rate_limit(exc)

    # Step 3: Persist outcome atomically with row lock + double-check duplicate protection.
    should_broadcast = False
    with transaction.atomic():
        locked = AICommentary.objects.select_for_update().get(pk=commentary.pk)
        if locked.status in (AICommentary.Status.GENERATED, AICommentary.Status.FALLBACK):
            return locked

        if generated_text is not None:
            locked.text = generated_text
            locked.status = AICommentary.Status.GENERATED
            locked.model_name = model_name
            locked.error_message = ""
            locked.save(update_fields=["text", "status", "model_name", "error_message", "updated_at"])
            should_broadcast = True
        else:
            locked.retry_count += 1
            locked.error_message = error_note
            if fast_fallback or locked.retry_count >= retries_cap:
                if use_fallback:
                    locked.text = build_fallback_commentary(ball)
                    locked.status = AICommentary.Status.FALLBACK
                    locked.model_name = "deterministic-fallback"
                    should_broadcast = True
                else:
                    locked.status = AICommentary.Status.FAILED
            else:
                locked.status = AICommentary.Status.PENDING
            locked.save(
                update_fields=[
                    "text",
                    "status",
                    "model_name",
                    "error_message",
                    "retry_count",
                    "updated_at",
                ]
            )

        if should_broadcast:
            transaction.on_commit(lambda b=ball, c=locked: _broadcast_commentary(b, c))

        return locked


def process_pending_commentary_batch(
    *,
    limit: int = 10,
    client=None,
    allow_fallback: bool | None = None,
    max_retries: int | None = None,
    min_interval_seconds: float = 0.0,
    rate_limit_cooldown_seconds: float = 0.0,
    state: dict | None = None,
) -> int:
    """
    Process up to `limit` pending commentary jobs.

    When `state` (a mutable dict holding `last_ai_call_at` and `cooldown_until`)
    is provided by the long-running worker:
    - Jobs arriving during a 429 cooldown or within `min_interval_seconds` are
      immediately finalized with labeled deterministic FALLBACK (zero Gemini calls)
      so the live feed never lags and interactive Chat/Ask retain RPM headroom.
    - Jobs are picked newest-first when pacing is enabled so live moments aren't
      stuck behind stale backlog.
    """
    retries_cap = (
        int(max_retries)
        if max_retries is not None
        else int(getattr(settings, "COMMENTARY_MAX_RETRIES", 3))
    )
    order_fields = ("-created_at", "-id") if min_interval_seconds > 0 else ("created_at", "id")
    ball_ids = list(
        AICommentary.objects.filter(
            status=AICommentary.Status.PENDING,
            retry_count__lt=retries_cap,
        )
        .order_by(*order_fields)
        .values_list("ball_id", flat=True)[:limit]
    )

    processed = 0
    for ball_id in ball_ids:
        now = time.monotonic()
        skip_ai = False
        skip_reason = "Paced"

        if state is not None:
            cooldown_until = float(state.get("cooldown_until", 0.0))
            last_ai_call_at = state.get("last_ai_call_at")
            if now < cooldown_until:
                skip_ai = True
                skip_reason = "RateLimitCooldown"
            elif (
                min_interval_seconds > 0
                and last_ai_call_at is not None
                and (now - float(last_ai_call_at)) < min_interval_seconds
            ):
                skip_ai = True
                skip_reason = "Paced"

        def _mark_rate_limited(exc=None):
            if state is not None and rate_limit_cooldown_seconds > 0:
                cooldown = (
                    _parse_rate_limit_cooldown_seconds(exc, rate_limit_cooldown_seconds)
                    if exc is not None
                    else rate_limit_cooldown_seconds
                )
                state["cooldown_until"] = time.monotonic() + cooldown
                logger.warning(
                    "Entering commentary Gemini cooldown for %.1fs due to rate limit.",
                    cooldown,
                )

        if state is not None and not skip_ai:
            state["last_ai_call_at"] = time.monotonic()

        process_commentary_job(
            ball_id,
            client=client,
            allow_fallback=allow_fallback,
            max_retries=retries_cap,
            skip_ai=skip_ai,
            skip_reason=skip_reason,
            on_rate_limit=_mark_rate_limited,
        )
        processed += 1
    return processed
