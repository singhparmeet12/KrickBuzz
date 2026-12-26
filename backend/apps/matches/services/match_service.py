"""
Transactional match state machine and atomic sequence generation service.

All Ball persistence and Match aggregate updates execute inside a single
database transaction holding a row lock (SELECT ... FOR UPDATE) on Match so
concurrent writers cannot collide on `seq` or leave partial scoreboard state.

Phase 4 WebSocket broadcasting hooks cleanly into `on_persisted` via
`transaction.on_commit(...)` without coupling this service to Django Channels.
"""

from collections.abc import Callable
from dataclasses import dataclass
import random

from django.db import transaction

from apps.matches.models import Ball, Match

from .cricket_rules import MatchRuleError, apply_delivery_rules
from .delivery_generator import DeliverySpec, generate_delivery_spec
from .lineups import bowler_for_over, opening_batters
from .scoreboard import build_scoreboard_payload


class MatchNotFoundError(LookupError):
    """Raised when a requested match ID does not exist."""


class MatchStateError(MatchRuleError):
    """Raised when an operation is invalid for the match's current state."""


def build_ball_ws_message(
    match_id: str,
    ball_payload: dict,
    match_payload: dict | None = None,
) -> dict:
    """
    Canonical WebSocket JSON message for a delivery (live or DB replay).

    Provides both flat contract fields and nested `ball`/`match` payloads so
    evaluators and UI clients consume one consistent schema.
    """
    return {
        "type": "ball",
        "seq": ball_payload["seq"],
        "matchId": match_id,
        "innings": ball_payload["innings"],
        "over": ball_payload["overNumber"],
        "ballNumber": ball_payload["ballNumber"],
        "batterRuns": ball_payload["batterRuns"],
        "extraRuns": ball_payload["extraRuns"],
        "totalRuns": ball_payload["totalRuns"],
        "extraType": ball_payload["extraType"],
        "isLegal": ball_payload["isLegal"],
        "isWicket": ball_payload["isWicket"],
        "dismissalType": ball_payload["dismissalType"],
        "striker": ball_payload["striker"],
        "nonStriker": ball_payload["nonStriker"],
        "bowler": ball_payload["bowler"],
        "createdAt": ball_payload["createdAt"],
        "ball": ball_payload,
        "match": match_payload,
    }


@dataclass(frozen=True)
class DeliveryEvent:
    """
    Structured event emitted ONLY after a delivery transaction commits.

    Phase 4 consumes this payload to broadcast over Django Channels:
    {"type": "ball", "seq": <int>, ...}
    """

    seq: int
    match_id: str
    ball_payload: dict
    match_payload: dict
    innings_ended: bool
    match_status: str

    def to_ws_message(self) -> dict:
        """Shape expected by the Phase 4 native WebSocket contract."""
        return build_ball_ws_message(
            match_id=self.match_id,
            ball_payload=self.ball_payload,
            match_payload=self.match_payload,
        )


def serialize_ball_record(ball: Ball) -> dict:
    """Convert a persisted Ball model into the API/event camelCase contract dict."""
    return {
        "seq": ball.seq,
        "innings": ball.innings,
        "overNumber": ball.over_number,
        "ballNumber": ball.ball_number,
        "batterRuns": ball.batter_runs,
        "extraRuns": ball.extra_runs,
        "totalRuns": ball.total_runs,
        "extraType": ball.extra_type,
        "isLegal": ball.is_legal,
        "isWicket": ball.is_wicket,
        "dismissalType": ball.dismissal_type,
        "striker": ball.striker,
        "nonStriker": ball.non_striker,
        "bowler": ball.bowler,
        "createdAt": ball.created_at.isoformat(),
    }


def compute_match_result(match: Match) -> str:
    """Compute human-readable match result once the 2nd innings concludes."""
    if match.target_runs is None or match.first_innings_runs is None:
        return "Match completed"

    if match.total_runs >= match.target_runs:
        wickets_left = max(10 - match.total_wickets, 0)
        label = "wicket" if wickets_left == 1 else "wickets"
        return f"{match.batting_team} won by {wickets_left} {label}"

    if match.total_runs == match.first_innings_runs:
        return "Match tied"

    runs_margin = max(match.first_innings_runs - match.total_runs, 0)
    label = "run" if runs_margin == 1 else "runs"
    return f"{match.bowling_team} won by {runs_margin} {label}"


def transition_to_second_innings(match_id: str) -> Match:
    """Atomically advance a match from INNINGS_BREAK into the 2nd innings."""
    with transaction.atomic():
        try:
            match = Match.objects.select_for_update().get(pk=match_id)
        except Match.DoesNotExist as exc:
            raise MatchNotFoundError(f"Match '{match_id}' not found.") from exc

        if match.status != Match.Status.INNINGS_BREAK or match.current_innings != 1:
            raise MatchStateError(
                f"Cannot start 2nd innings when status={match.status}, innings={match.current_innings}."
            )

        first_runs = (
            match.first_innings_runs
            if match.first_innings_runs is not None
            else match.total_runs
        )
        new_batting_team = match.bowling_team
        new_bowling_team = match.batting_team
        striker, non_striker = opening_batters(new_batting_team)
        bowler = bowler_for_over(new_bowling_team, 1)

        match.current_innings = 2
        match.status = Match.Status.LIVE
        match.batting_team = new_batting_team
        match.bowling_team = new_bowling_team
        match.first_innings_runs = first_runs
        match.target_runs = first_runs + 1
        match.total_runs = 0
        match.total_wickets = 0
        match.legal_balls = 0
        match.extras_total = 0
        match.current_striker = striker
        match.current_non_striker = non_striker
        match.current_bowler = bowler
        match.result_summary = ""
        match.save()
        return match


def reset_demo_match_for_new_loop(match_id: str) -> Match:
    """
    Explicitly reset a COMPLETED match for continuous demo looping (--loop).

    Preserves `last_seq` monotonicity so existing WebSocket clients never see
    regressing sequence numbers! Old balls remain untouched in DB history.
    """
    with transaction.atomic():
        try:
            match = Match.objects.select_for_update().get(pk=match_id)
        except Match.DoesNotExist as exc:
            raise MatchNotFoundError(f"Match '{match_id}' not found.") from exc

        if match.status != Match.Status.COMPLETED:
            raise MatchStateError("Only a COMPLETED match may be restarted for a new loop.")

        striker, non_striker = opening_batters(match.team_a)
        bowler = bowler_for_over(match.team_b, 1)

        match.status = Match.Status.LIVE
        match.batting_team = match.team_a
        match.bowling_team = match.team_b
        match.current_innings = 1
        match.first_innings_runs = None
        match.target_runs = None
        match.total_runs = 0
        match.total_wickets = 0
        match.legal_balls = 0
        match.extras_total = 0
        match.current_striker = striker
        match.current_non_striker = non_striker
        match.current_bowler = bowler
        match.result_summary = ""
        match.save()
        return match


def record_delivery(
    match_id: str,
    spec: DeliverySpec | None = None,
    *,
    rng: random.Random | None = None,
    on_persisted: Callable[[DeliveryEvent], None] | None = None,
) -> DeliveryEvent:
    """
    Atomically allocate `seq`, validate & persist a Ball, and update Match state.

    Steps:
    1. Lock Match row with SELECT ... FOR UPDATE inside transaction.atomic().
    2. Validate match status and apply pure cricket rules.
    3. Increment last_seq strictly by 1 and persist Ball.
    4. Update Match aggregates and transition innings/completion if ended.
    5. Fire `on_persisted(event)` strictly inside transaction.on_commit().
    """
    with transaction.atomic():
        try:
            match = Match.objects.select_for_update().get(pk=match_id)
        except Match.DoesNotExist as exc:
            raise MatchNotFoundError(f"Match '{match_id}' not found.") from exc

        if match.status != Match.Status.LIVE:
            raise MatchStateError(
                f"Match '{match_id}' is not LIVE (current status: {match.status})."
            )

        delivery_spec = spec if spec is not None else generate_delivery_spec(rng=rng)
        outcome = apply_delivery_rules(match, delivery_spec)

        next_seq = match.last_seq + 1
        ball = Ball.objects.create(
            match=match,
            innings=outcome.innings,
            seq=next_seq,
            over_number=outcome.over_number,
            ball_number=outcome.ball_number,
            batter_runs=outcome.batter_runs,
            extra_runs=outcome.extra_runs,
            total_runs=outcome.total_runs,
            extra_type=outcome.extra_type,
            is_legal=outcome.is_legal,
            is_wicket=outcome.is_wicket,
            dismissal_type=outcome.dismissal_type,
            striker=outcome.striker,
            non_striker=outcome.non_striker,
            bowler=outcome.bowler,
        )

        match.last_seq = next_seq
        match.total_runs = outcome.new_total_runs
        match.total_wickets = outcome.new_total_wickets
        match.legal_balls = outcome.new_legal_balls
        match.extras_total = outcome.new_extras_total
        match.current_striker = outcome.next_striker
        match.current_non_striker = outcome.next_non_striker
        match.current_bowler = outcome.next_bowler

        if outcome.innings_ended:
            if match.current_innings == 1:
                match.first_innings_runs = match.total_runs
                match.target_runs = match.total_runs + 1
                match.status = Match.Status.INNINGS_BREAK
            else:
                match.status = Match.Status.COMPLETED
                match.result_summary = compute_match_result(match)

        match.save()

        event = DeliveryEvent(
            seq=ball.seq,
            match_id=match.id,
            ball_payload=serialize_ball_record(ball),
            match_payload=build_scoreboard_payload(match),
            innings_ended=outcome.innings_ended,
            match_status=match.status,
        )

        if on_persisted is not None:
            transaction.on_commit(lambda: on_persisted(event))

        return event
