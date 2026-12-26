"""
Grounded 'Ask the Match' Gemini service.

CRITICAL ACCURACY GUARANTEE:
1. All match aggregates (score, run rate, top scorer, top wicket-taker,
   boundaries, last 5 overs) are calculated deterministically in Python from
   persisted PostgreSQL `Match` and `Ball` rows.
2. Client-supplied scores or context are never accepted or forwarded.
3. Gemini receives ONLY the structured database JSON context and is instructed
   to refuse any question whose answer is absent from that context.
4. Missing API key, timeouts, provider outages, or empty responses fail closed
   with `AskServiceUnavailableError` (HTTP 503).
"""

from collections import defaultdict
import json
import logging
import re

from django.conf import settings
from google import genai
from google.genai import types

from apps.matches.models import Ball, Match
from apps.matches.services import build_scoreboard_payload

logger = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"\s+")

_ASK_SYSTEM_INSTRUCTION = (
    "You are Krikbuzz Live's grounded cricket match assistant. "
    "Answer the user's question using ONLY the facts inside MATCH_CONTEXT.\n"
    "STRICT GROUNDING RULES:\n"
    "- Quote numbers directly from MATCH_CONTEXT. Do NOT calculate new averages "
    "or invent missing statistics.\n"
    "- NEVER invent scores, wickets, overs, players, toss details, pitch reports, "
    "weather, venue info, career records, or events not present in MATCH_CONTEXT.\n"
    "- Distinguish unavailable data from zero (for example, if topWicketTaker is null "
    "because no bowler has taken a wicket yet, state that no bowler wicket has been recorded).\n"
    "- If the requested information is NOT present in MATCH_CONTEXT, explicitly reply: "
    "'The available match data does not contain that information.'\n"
    "- Keep answers concise (1-3 sentences), factual, and natural."
)


class AskError(Exception):
    """Base error for Ask the Match."""


class AskMatchNotFoundError(AskError):
    """Raised when the requested match does not exist."""


class AskValidationError(AskError):
    """Raised when question text is missing, blank, or too long."""


class AskServiceUnavailableError(AskError):
    """Raised when Gemini cannot safely answer (mapped to HTTP 503)."""


def _create_genai_client(api_key: str, timeout_ms: int):
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms, api_version="v1beta"),
    )


def normalize_question(raw_question: str) -> str:
    if not isinstance(raw_question, str):
        raise AskValidationError("Question must be a string.")
    cleaned = _WHITESPACE_RE.sub(" ", raw_question).strip()
    if not cleaned:
        raise AskValidationError("Question cannot be empty.")
    max_len = int(getattr(settings, "ASK_MAX_QUESTION_LENGTH", 300))
    if len(cleaned) > max_len:
        raise AskValidationError(f"Question cannot exceed {max_len} characters.")
    return cleaned


def build_match_context(match_id: str) -> dict:
    """
    Build a structured, deterministic factual context from persisted Match and Ball rows.
    """
    try:
        match = Match.objects.get(pk=match_id)
    except Match.DoesNotExist as exc:
        raise AskMatchNotFoundError(f"Match '{match_id}' not found.") from exc

    balls = list(Ball.objects.filter(match=match).order_by("seq"))

    batter_stats: dict[str, dict] = defaultdict(
        lambda: {"runs": 0, "ballsFaced": 0, "fours": 0, "sixes": 0}
    )
    bowler_stats: dict[str, dict] = defaultdict(
        lambda: {"wickets": 0, "runsConceded": 0, "legalBalls": 0}
    )
    over_buckets: dict[int, dict] = defaultdict(
        lambda: {"runs": 0, "wickets": 0, "boundaries": 0, "extras": 0, "legalBalls": 0}
    )

    total_fours = 0
    total_sixes = 0
    total_wickets_match = 0

    for b in balls:
        # Batter stats (wides don't count as balls faced).
        if b.extra_type != Ball.ExtraType.WIDE:
            batter_stats[b.striker]["ballsFaced"] += 1
        batter_stats[b.striker]["runs"] += b.batter_runs
        if b.batter_runs == 4:
            batter_stats[b.striker]["fours"] += 1
            total_fours += 1
        elif b.batter_runs == 6:
            batter_stats[b.striker]["sixes"] += 1
            total_sixes += 1

        # Bowler stats (byes/leg-byes not charged to bowler; run-outs not credited to bowler).
        if b.extra_type not in (Ball.ExtraType.BYE, Ball.ExtraType.LEG_BYE):
            bowler_stats[b.bowler]["runsConceded"] += b.total_runs
        if b.is_legal:
            bowler_stats[b.bowler]["legalBalls"] += 1
        if b.is_wicket:
            total_wickets_match += 1
            if b.dismissal_type != Ball.DismissalType.RUN_OUT:
                bowler_stats[b.bowler]["wickets"] += 1

        # Current innings over-by-over summary.
        if b.innings == match.current_innings:
            ov = over_buckets[b.over_number]
            ov["runs"] += b.total_runs
            ov["extras"] += b.extra_runs
            if b.is_legal:
                ov["legalBalls"] += 1
            if b.is_wicket:
                ov["wickets"] += 1
            if b.batter_runs in (4, 6):
                ov["boundaries"] += 1

    batting_leaderboard = [
        {"player": name, **stats}
        for name, stats in sorted(
            batter_stats.items(),
            key=lambda kv: (-kv[1]["runs"], kv[1]["ballsFaced"], kv[0]),
        )
    ]
    bowling_leaderboard = [
        {"player": name, **stats}
        for name, stats in sorted(
            bowler_stats.items(),
            key=lambda kv: (-kv[1]["wickets"], kv[1]["runsConceded"], kv[0]),
        )
    ]

    top_scorer = batting_leaderboard[0] if batting_leaderboard else None
    top_wicket_taker = (
        bowling_leaderboard[0]
        if bowling_leaderboard and bowling_leaderboard[0]["wickets"] > 0
        else None
    )

    last_five_over_nums = sorted(over_buckets.keys())[-5:]
    last_five_overs = [
        {"over": ov_num, **over_buckets[ov_num]} for ov_num in last_five_over_nums
    ]

    recent_deliveries = [
        {
            "seq": b.seq,
            "innings": b.innings,
            "overBall": f"{b.over_number}.{b.ball_number}",
            "striker": b.striker,
            "bowler": b.bowler,
            "batterRuns": b.batter_runs,
            "extraRuns": b.extra_runs,
            "totalRuns": b.total_runs,
            "extraType": b.extra_type,
            "isWicket": b.is_wicket,
            "dismissalType": b.dismissal_type,
        }
        for b in balls[-12:]
    ]

    scoreboard = build_scoreboard_payload(match)
    return {
        "scoreboard": scoreboard,
        "totalDeliveriesPersisted": len(balls),
        "totalFours": total_fours,
        "totalSixes": total_sixes,
        "totalBoundaries": total_fours + total_sixes,
        "totalWicketsInMatch": total_wickets_match,
        "topScorer": top_scorer,
        "topWicketTaker": top_wicket_taker,
        "battingStats": batting_leaderboard,
        "bowlingStats": bowling_leaderboard,
        "lastFiveOvers": last_five_overs,
        "recentDeliveries": recent_deliveries,
        "unavailableData": [
            "career player statistics",
            "toss decision",
            "weather and pitch report",
            "stadium attendance",
            "historical matches outside this database record",
        ],
    }


def ask_the_match(
    match_id: str,
    raw_question: str,
    *,
    client=None,
) -> str:
    """
    Answer a fan question grounded exclusively in persisted DB match facts.
    """
    question = normalize_question(raw_question)
    context = build_match_context(match_id)

    model_name = getattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    timeout_ms = max(int(getattr(settings, "GEMINI_TIMEOUT_MS", 15000)), 10000)

    if client is None:
        api_key = getattr(settings, "GEMINI_API_KEY", "").strip()
        if not api_key:
            logger.error("Ask the Match unavailable: GEMINI_API_KEY is not configured.")
            raise AskServiceUnavailableError("The match assistant is temporarily unavailable.")
        try:
            client = _create_genai_client(api_key=api_key, timeout_ms=timeout_ms)
        except Exception:
            logger.exception("Failed to initialize Gemini client for Ask the Match.")
            raise AskServiceUnavailableError("The match assistant is temporarily unavailable.")

    prompt = (
        f"MATCH_CONTEXT:\n{json.dumps(context, separators=(',', ':'))}\n\n"
        f"USER_QUESTION:\n{question}"
    )

    try:
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=_ASK_SYSTEM_INSTRUCTION,
                max_output_tokens=260,
            ),
        )
    except Exception as exc:
        status_code = getattr(exc, "code", None)
        reason = getattr(exc, "message", "") or ""
        if "AIza" in str(reason) or "AQ." in str(reason):
            reason = "redacted"
        logger.error(
            "Ask the Match Gemini request failed | error=%s status=%s detail=%s",
            type(exc).__name__,
            status_code,
            str(reason)[:160],
        )
        raise AskServiceUnavailableError("The match assistant is temporarily unavailable.")

    answer = (getattr(response, "text", None) or "").strip()
    if not answer:
        logger.error("Ask the Match received empty response from Gemini.")
        raise AskServiceUnavailableError("The match assistant is temporarily unavailable.")

    return answer
