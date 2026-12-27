"""
Transactional prediction submission, authoritative over locking, and idempotent scoring.

Uses SELECT ... FOR UPDATE on the Match row to serialize prediction submission
and over-start delivery writes, eliminating race conditions.
"""

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.matches.models import Ball, Match
from apps.predictions.models import Prediction

from .leaderboard import get_leaderboard
from .scoring import score_prediction


class PredictionError(Exception):
    """Base error for prediction domain violations."""


class PredictionMatchNotFoundError(PredictionError):
    """Raised when the target match does not exist."""


class PredictionLockedError(PredictionError):
    """Raised when the target over has already started or match/innings closed."""


class DuplicatePredictionError(PredictionError):
    """Raised when a user already submitted a prediction for that match/innings/over."""


class InvalidPredictionError(PredictionError):
    """Raised when innings or over_number violates match constraints."""


def _current_over_balls_desc(match_id: str, innings: int, over_number: int) -> list[Ball]:
    """
    Return the contiguous tail of deliveries for the MOST RECENT occurrence of
    (match_id, innings, over_number), avoiding cross-loop contamination when
    continuous demo matches restart with preserved monotonic `seq`.
    """
    candidates = list(
        Ball.objects.filter(
            match_id=match_id,
            innings=innings,
            over_number=over_number,
        ).order_by("-seq")[:40]
    )
    if not candidates:
        return []
    contiguous = [candidates[0]]
    prev_seq = candidates[0].seq
    for ball in candidates[1:]:
        if prev_seq - ball.seq == 1:
            contiguous.append(ball)
            prev_seq = ball.seq
        else:
            break
    return contiguous


def has_over_started(
    match_id: str,
    innings: int,
    over_number: int,
    *,
    match: Match | None = None,
) -> bool:
    """
    Return True if the target over has started in the CURRENT match loop.

    When `match` is provided (always true inside `submit_prediction`), we
    compare strictly against the active innings/over state and the latest
    delivery so old balls from previous demo loops never lock future overs.
    """
    if match is not None:
        if innings < match.current_innings:
            return True
        if innings > match.current_innings:
            return False
        completed_overs = match.legal_balls // 6
        current_over = completed_overs + 1
        if over_number <= completed_overs:
            return True
        if over_number > current_over:
            return False
        # Target is the exact current over: locked once ANY ball (incl. wide/no-ball)
        # has been bowled in it as the latest delivery.
        latest = Ball.objects.filter(match_id=match_id).order_by("-seq").only("innings", "over_number").first()
        return bool(
            latest is not None
            and latest.innings == innings
            and latest.over_number == over_number
        )

    return Ball.objects.filter(
        match_id=match_id,
        innings=innings,
        over_number=over_number,
    ).exists()


def is_over_complete(match_id: str, innings: int, over_number: int) -> bool:
    """Return True when the latest occurrence of this over has >= 6 LEGAL deliveries."""
    recent_over_balls = _current_over_balls_desc(match_id, innings, over_number)
    return sum(1 for ball in recent_over_balls if ball.is_legal) >= 6


def submit_prediction(
    *,
    user,
    match_id: str,
    innings: int,
    over_number: int,
    bucket: str,
) -> Prediction:
    """
    Submit a locked-safe over prediction inside a transaction holding the Match row lock.

    Rejects:
    - Unknown matches
    - Completed matches
    - Invalid innings or over numbers
    - Past innings
    - Overs where any delivery has already been persisted
    - Duplicate prediction for (user, match, innings, over_number)
    """
    with transaction.atomic():
        try:
            match = Match.objects.select_for_update().get(pk=match_id)
        except Match.DoesNotExist as exc:
            raise PredictionMatchNotFoundError(f"Match '{match_id}' not found.") from exc

        if match.status == Match.Status.COMPLETED:
            raise PredictionLockedError("Match is completed; predictions are closed.")

        if innings not in (1, 2):
            raise InvalidPredictionError("Innings must be 1 or 2.")

        if over_number < 1 or over_number > match.overs_limit:
            raise InvalidPredictionError(
                f"Over number must be between 1 and {match.overs_limit}."
            )

        if innings < match.current_innings:
            raise PredictionLockedError(
                f"Innings {innings} has already concluded; predictions are closed."
            )

        if has_over_started(match_id, innings, over_number, match=match):
            raise PredictionLockedError(
                f"Predictions for innings {innings}, over {over_number} are locked because the over has already started."
            )

        try:
            with transaction.atomic():
                prediction = Prediction.objects.create(
                    user=user,
                    match=match,
                    innings=innings,
                    over_number=over_number,
                    bucket=bucket,
                    status=Prediction.Status.PENDING,
                    points=None,
                    actual_runs=None,
                    actual_bucket=None,
                    scored_at=None,
                )
        except IntegrityError as exc:
            raise DuplicatePredictionError(
                f"You already submitted a prediction for innings {innings}, over {over_number}."
            ) from exc

        return prediction


def lock_predictions_for_over(match_id: str, innings: int, over_number: int) -> int:
    """Mark PENDING predictions for an over as LOCKED once the over begins."""
    return Prediction.objects.filter(
        match_id=match_id,
        innings=innings,
        over_number=over_number,
        status=Prediction.Status.PENDING,
    ).update(status=Prediction.Status.LOCKED)


def score_completed_over(match_id: str, innings: int, over_number: int) -> dict | None:
    """
    Idempotently score all unscored predictions for a completed over.

    Returns a summary dictionary including updated leaderboard rankings when at
    least one prediction was newly scored, or None when the over is incomplete
    or no unscored predictions remain.
    """
    with transaction.atomic():
        if not Match.objects.select_for_update().filter(pk=match_id).exists():
            return None

        if not is_over_complete(match_id, innings, over_number):
            return None

        recent_over_balls = _current_over_balls_desc(match_id, innings, over_number)
        actual_runs = sum(ball.total_runs for ball in recent_over_balls)

        unscored = list(
            Prediction.objects.select_for_update()
            .filter(
                match_id=match_id,
                innings=innings,
                over_number=over_number,
            )
            .exclude(status=Prediction.Status.SCORED)
        )
        if not unscored:
            return None

        now = timezone.now()
        last_actual_bucket = None
        for pred in unscored:
            points, actual_bucket = score_prediction(pred.bucket, actual_runs)
            pred.points = points
            pred.actual_runs = actual_runs
            pred.actual_bucket = actual_bucket
            pred.status = Prediction.Status.SCORED
            pred.scored_at = now
            pred.save(
                update_fields=[
                    "points",
                    "actual_runs",
                    "actual_bucket",
                    "status",
                    "scored_at",
                ]
            )
            last_actual_bucket = actual_bucket

        rankings = get_leaderboard(match_id)

    return {
        "matchId": match_id,
        "innings": innings,
        "over": over_number,
        "actualRuns": actual_runs,
        "actualBucket": last_actual_bucket,
        "scoredCount": len(unscored),
        "rankings": rankings,
    }
