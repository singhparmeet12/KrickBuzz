"""Pure prediction scoring rules (side-effect free)."""

BUCKET_ORDER: tuple[str, ...] = ("0-5", "6-10", "11+")

EXACT_MATCH_POINTS = 10
ADJACENT_BUCKET_POINTS = 3
INCORRECT_BUCKET_POINTS = 0


def bucket_for_runs(actual_runs: int) -> str:
    """Map total runs scored in a completed over (including extras) to its bucket."""
    if actual_runs < 0:
        raise ValueError("actual_runs cannot be negative.")
    if actual_runs <= 5:
        return "0-5"
    if actual_runs <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted_bucket: str, actual_runs: int) -> tuple[int, str]:
    """
    Score a prediction bucket against total runs in a completed over.

    Returns (points, actual_bucket):
    - Exact bucket match: 10 points
    - Adjacent bucket:     3 points
    - Non-adjacent bucket: 0 points
    """
    if predicted_bucket not in BUCKET_ORDER:
        raise ValueError(f"Unsupported prediction bucket: {predicted_bucket!r}")

    actual_bucket = bucket_for_runs(actual_runs)
    distance = abs(
        BUCKET_ORDER.index(predicted_bucket) - BUCKET_ORDER.index(actual_bucket)
    )
    if distance == 0:
        return EXACT_MATCH_POINTS, actual_bucket
    if distance == 1:
        return ADJACENT_BUCKET_POINTS, actual_bucket
    return INCORRECT_BUCKET_POINTS, actual_bucket
