"""Leaderboard aggregation service backed strictly by persisted SCORED predictions."""

from django.db.models import Count, Q, Sum
from django.db.models.functions import Lower

from apps.predictions.models import Prediction


def get_leaderboard(match_id: str) -> list[dict]:
    """
    Compute the match leaderboard from persisted SCORED predictions.

    Deterministic ordering:
    1. Total points descending
    2. Correct predictions (10-pt exact matches) descending
    3. Display name ascending (case-insensitive)
    4. User ID ascending

    Never exposes email addresses, password hashes, JWTs, or role/staff flags.
    """
    rows = (
        Prediction.objects.filter(
            match_id=match_id,
            status=Prediction.Status.SCORED,
        )
        .values("user_id", "user__name")
        .annotate(
            total_points=Sum("points"),
            correct_predictions=Count("id", filter=Q(points=10)),
            total_predictions=Count("id"),
            name_lower=Lower("user__name"),
        )
        .order_by(
            "-total_points",
            "-correct_predictions",
            "name_lower",
            "user_id",
        )
    )

    rankings: list[dict] = []
    for rank, row in enumerate(rows, start=1):
        total_preds = row["total_predictions"] or 0
        correct_preds = row["correct_predictions"] or 0
        accuracy = round((correct_preds * 100.0) / total_preds, 1) if total_preds > 0 else 0.0
        rankings.append(
            {
                "rank": rank,
                "userId": str(row["user_id"]),
                "name": row["user__name"],
                "totalPoints": row["total_points"] or 0,
                "correctPredictions": correct_preds,
                "totalPredictions": total_preds,
                "accuracy": accuracy,
            }
        )
    return rankings
