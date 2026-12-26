"""
Pure cricket rules engine.

Validates a DeliverySpec against the current Match state and calculates exact
delivery metadata, strike rotation, bowler rotation, updated aggregates, and
innings completion without touching the database.
"""

from dataclasses import dataclass

from apps.matches.models import Ball, Match

from .delivery_generator import DeliverySpec
from .lineups import bowler_for_over, next_batter_for, opening_batters


class MatchRuleError(ValueError):
    """Raised when a delivery violates cricket rules or current match state."""


@dataclass(frozen=True)
class DeliveryOutcome:
    """Validated, fully resolved effect of a single delivery."""

    innings: int
    over_number: int
    ball_number: int
    batter_runs: int
    extra_runs: int
    total_runs: int
    extra_type: str | None
    is_legal: bool
    is_wicket: bool
    dismissal_type: str | None
    striker: str
    non_striker: str
    bowler: str
    next_striker: str
    next_non_striker: str
    next_bowler: str
    new_legal_balls: int
    new_total_runs: int
    new_total_wickets: int
    new_extras_total: int
    over_completed: bool
    innings_ended: bool


ILLEGAL_EXTRAS = {Ball.ExtraType.WIDE, Ball.ExtraType.NO_BALL}
NO_BATTER_RUN_EXTRAS = {Ball.ExtraType.WIDE, Ball.ExtraType.BYE, Ball.ExtraType.LEG_BYE}
VALID_EXTRAS = {choice.value for choice in Ball.ExtraType}
VALID_DISMISSALS = {choice.value for choice in Ball.DismissalType}


def validate_delivery_spec(spec: DeliverySpec) -> bool:
    """Validate DeliverySpec fields and return whether the delivery is legal."""
    if spec.batter_runs < 0 or spec.batter_runs > 6:
        raise MatchRuleError("batter_runs must be between 0 and 6.")
    if spec.extra_runs < 0 or spec.extra_runs > 5:
        raise MatchRuleError("extra_runs must be between 0 and 5.")

    if spec.extra_type is not None and spec.extra_type not in VALID_EXTRAS:
        raise MatchRuleError(f"Unsupported extra_type: {spec.extra_type}")

    if spec.extra_type in NO_BATTER_RUN_EXTRAS and spec.batter_runs != 0:
        raise MatchRuleError(f"{spec.extra_type} cannot include batter_runs.")
    if spec.extra_type is not None and spec.extra_runs < 1:
        raise MatchRuleError(f"{spec.extra_type} must include at least 1 extra run.")
    if spec.extra_type is None and spec.extra_runs != 0:
        raise MatchRuleError("extra_runs must be 0 when extra_type is None.")

    is_legal = spec.extra_type not in ILLEGAL_EXTRAS

    if spec.is_wicket:
        if spec.dismissal_type not in VALID_DISMISSALS:
            raise MatchRuleError("A valid dismissal_type is required when is_wicket is True.")
        if spec.extra_type == Ball.ExtraType.NO_BALL and spec.dismissal_type != Ball.DismissalType.RUN_OUT:
            raise MatchRuleError("On a NO_BALL, only RUN_OUT dismissal is supported.")
        if spec.extra_type == Ball.ExtraType.WIDE and spec.dismissal_type not in (
            Ball.DismissalType.RUN_OUT,
            Ball.DismissalType.STUMPED,
        ):
            raise MatchRuleError("On a WIDE, only RUN_OUT or STUMPED dismissal is supported.")
    elif spec.dismissal_type is not None:
        raise MatchRuleError("dismissal_type must be None when is_wicket is False.")

    return is_legal


def _completed_running_runs(spec: DeliverySpec) -> int:
    """Runs that determine mid-over strike rotation."""
    if spec.extra_type == Ball.ExtraType.WIDE:
        # 1st wide run is the penalty; additional runs represent completed running.
        return max(spec.extra_runs - 1, 0)
    if spec.extra_type in (Ball.ExtraType.BYE, Ball.ExtraType.LEG_BYE):
        return spec.extra_runs
    # Legal delivery or NO_BALL: batter runs determine crossing.
    return spec.batter_runs


def apply_delivery_rules(match: Match, spec: DeliverySpec) -> DeliveryOutcome:
    """
    Validate and resolve `spec` against `match` without mutating the DB.

    Raises MatchRuleError if the match is not LIVE, the innings has already
    ended, or the delivery violates scoring constraints.
    """
    if match.status != Match.Status.LIVE:
        raise MatchRuleError(f"Cannot record delivery when match status is {match.status}.")

    max_legal_balls = match.overs_limit * 6
    if match.total_wickets >= 10:
        raise MatchRuleError("Innings has already ended (all out).")
    if match.legal_balls >= max_legal_balls:
        raise MatchRuleError("Innings has already ended (overs limit reached).")
    if (
        match.current_innings == 2
        and match.target_runs is not None
        and match.total_runs >= match.target_runs
    ):
        raise MatchRuleError("Match has already ended (target reached).")

    is_legal = validate_delivery_spec(spec)
    total_runs = spec.batter_runs + spec.extra_runs

    # Resolve current crease players (safe defaults if a test created a bare Match).
    default_striker, default_non_striker = opening_batters(match.batting_team)
    striker = match.current_striker or default_striker
    non_striker = match.current_non_striker or default_non_striker
    current_over_idx = (match.legal_balls // 6) + 1
    bowler = match.current_bowler or bowler_for_over(match.bowling_team, current_over_idx)

    # Compute over/ball coordinates using legal deliveries only.
    if is_legal:
        new_legal_balls = match.legal_balls + 1
        over_number = ((new_legal_balls - 1) // 6) + 1
        ball_number = ((new_legal_balls - 1) % 6) + 1
        over_completed = (new_legal_balls % 6) == 0
    else:
        new_legal_balls = match.legal_balls
        over_number = (match.legal_balls // 6) + 1
        ball_number = (match.legal_balls % 6) + 1
        over_completed = False

    new_total_runs = match.total_runs + total_runs
    new_total_wickets = match.total_wickets + (1 if spec.is_wicket else 0)
    new_extras_total = match.extras_total + spec.extra_runs

    # Strike rotation & wicket replacement (simplification: striker is replaced on dismissal).
    next_striker = striker
    next_non_striker = non_striker
    if spec.is_wicket and new_total_wickets < 10:
        next_striker = next_batter_for(match.batting_team, new_total_wickets)
    if _completed_running_runs(spec) % 2 == 1:
        next_striker, next_non_striker = next_non_striker, next_striker

    # Check innings completion.
    target_reached = (
        match.current_innings == 2
        and match.target_runs is not None
        and new_total_runs >= match.target_runs
    )
    innings_ended = (
        new_total_wickets >= 10
        or new_legal_balls >= max_legal_balls
        or target_reached
    )

    # End-of-over strike swap & next bowler assignment.
    next_bowler = bowler
    if over_completed and not innings_ended:
        next_striker, next_non_striker = next_non_striker, next_striker
        next_bowler = bowler_for_over(match.bowling_team, over_number + 1)

    return DeliveryOutcome(
        innings=match.current_innings,
        over_number=over_number,
        ball_number=ball_number,
        batter_runs=spec.batter_runs,
        extra_runs=spec.extra_runs,
        total_runs=total_runs,
        extra_type=spec.extra_type,
        is_legal=is_legal,
        is_wicket=spec.is_wicket,
        dismissal_type=spec.dismissal_type,
        striker=striker,
        non_striker=non_striker,
        bowler=bowler,
        next_striker=next_striker,
        next_non_striker=next_non_striker,
        next_bowler=next_bowler,
        new_legal_balls=new_legal_balls,
        new_total_runs=new_total_runs,
        new_total_wickets=new_total_wickets,
        new_extras_total=new_extras_total,
        over_completed=over_completed,
        innings_ended=innings_ended,
    )
