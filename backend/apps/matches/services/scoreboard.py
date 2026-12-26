"""Scoreboard calculation and verification service using Decimal precision."""

from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Q, Sum

from apps.matches.models import Ball, Match


def format_overs(legal_balls: int) -> str:
    """Format legal deliveries as cricket overs notation (e.g. 45 -> '7.3')."""
    completed_overs, balls_in_over = divmod(max(legal_balls, 0), 6)
    return f"{completed_overs}.{balls_in_over}"


def calculate_run_rate(total_runs: int, legal_balls: int) -> Decimal:
    """Return runs per legal over rounded to 2 decimal places."""
    if legal_balls <= 0:
        return Decimal("0.00")
    rate = (Decimal(total_runs) * Decimal(6)) / Decimal(legal_balls)
    return rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_required_run_rate(remaining_runs: int, remaining_balls: int) -> Decimal | None:
    """Return required run rate during a chase, or None when no legal balls remain."""
    if remaining_runs <= 0:
        return Decimal("0.00")
    if remaining_balls <= 0:
        return None
    rate = (Decimal(remaining_runs) * Decimal(6)) / Decimal(remaining_balls)
    return rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build_scoreboard_payload(match: Match) -> dict:
    """Build a contract-consistent scoreboard dictionary from persisted Match state."""
    remaining_balls = max((match.overs_limit * 6) - match.legal_balls, 0)
    runs_remaining = None
    required_run_rate = None
    if match.current_innings == 2 and match.target_runs is not None:
        runs_remaining = max(match.target_runs - match.total_runs, 0)
        rrr = calculate_required_run_rate(runs_remaining, remaining_balls)
        required_run_rate = float(rrr) if rrr is not None else None

    return {
        "id": match.id,
        "name": match.name,
        "status": match.status,
        "battingTeam": match.batting_team,
        "bowlingTeam": match.bowling_team,
        "currentInnings": match.current_innings,
        "totalRuns": match.total_runs,
        "totalWickets": match.total_wickets,
        "legalBalls": match.legal_balls,
        "extrasTotal": match.extras_total,
        "oversDisplay": format_overs(match.legal_balls),
        "runRate": float(calculate_run_rate(match.total_runs, match.legal_balls)),
        "targetRuns": match.target_runs,
        "runsRemaining": runs_remaining,
        "remainingBalls": remaining_balls,
        "requiredRunRate": required_run_rate,
        "oversLimit": match.overs_limit,
        "lastSeq": match.last_seq,
        "currentStriker": match.current_striker,
        "currentNonStriker": match.current_non_striker,
        "currentBowler": match.current_bowler,
        "resultSummary": match.result_summary,
    }


def recompute_innings_totals(match: Match, innings: int | None = None) -> dict:
    """
    Recompute scoreboard totals directly from persisted Ball records.

    Useful for auditing consistency between denormalized Match aggregates and
    immutable Ball history.
    """
    target_innings = innings or match.current_innings
    agg = Ball.objects.filter(match=match, innings=target_innings).aggregate(
        total_runs=Sum("total_runs"),
        extras_total=Sum("extra_runs"),
        total_wickets=Count("id", filter=Q(is_wicket=True)),
        legal_balls=Count("id", filter=Q(is_legal=True)),
    )
    total_runs = agg["total_runs"] or 0
    extras_total = agg["extras_total"] or 0
    total_wickets = agg["total_wickets"] or 0
    legal_balls = agg["legal_balls"] or 0
    return {
        "innings": target_innings,
        "totalRuns": total_runs,
        "extrasTotal": extras_total,
        "totalWickets": total_wickets,
        "legalBalls": legal_balls,
        "oversDisplay": format_overs(legal_balls),
        "runRate": float(calculate_run_rate(total_runs, legal_balls)),
    }
