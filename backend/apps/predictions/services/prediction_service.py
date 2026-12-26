"""
Transactional prediction submission, authoritative over locking, and idempotent scoring.

Uses SELECT ... FOR UPDATE on the Match row to serialize prediction submission
and over-start delivery writes, eliminating race conditions.
"""

from django.db import IntegrityError, transaction
from django.db.models import Sum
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


def has_over_started(match_id: str, innings: int, over_number: int) -> bool:
    """Return True if at least one delivery (legal or illegal) exists for this over."""
    return Ball.objects.filter(
        match_id=match_id,
        innings=innings,
        over_number=over_number,
    ).exists()


def is_over_complete(match_id: str, innings: int, over_number: int) -> bool:
    """Return True when at least 6 LEGAL deliveries have been persisted for this over."""
    legal_count = Ball.objects.filter(
        match_id=match_id,
        innings=innings,
        over_number=over_number,
        is_legal=True,
    ).count()
    return legal_count >= 6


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

        if has_over_started(match_id, innings, over_number):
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

        actual_runs = (
            Ball.objects.filter(
                match_id=match_id,
                innings=innings,
                over_number=over_number,
            ).aggregate(total=Sum("total_runs"))["total"]
            or 0
        )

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
