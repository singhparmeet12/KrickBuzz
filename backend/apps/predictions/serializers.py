from rest_framework import serializers

from apps.predictions.models import Prediction


class PredictionCreateSerializer(serializers.Serializer):
    """
    Validates POST /api/matches/:id/predictions input.

    Any client-supplied points, correctness, status, or lock fields are
    intentionally excluded so the server remains the sole authority.
    """

    innings = serializers.IntegerField(required=True, min_value=1, max_value=2)
    over = serializers.IntegerField(required=True, min_value=1)
    bucket = serializers.ChoiceField(
        required=True,
        choices=Prediction.Bucket.choices,
    )


class PredictionSerializer(serializers.ModelSerializer):
    """Public representation of a user's persisted prediction."""

    id = serializers.CharField(read_only=True)
    matchId = serializers.CharField(source="match_id", read_only=True)
    over = serializers.IntegerField(source="over_number", read_only=True)
    actualRuns = serializers.IntegerField(source="actual_runs", read_only=True, allow_null=True)
    actualBucket = serializers.CharField(source="actual_bucket", read_only=True, allow_null=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    scoredAt = serializers.DateTimeField(source="scored_at", read_only=True, allow_null=True)

    class Meta:
        model = Prediction
        fields = (
            "id",
            "matchId",
            "innings",
            "over",
            "bucket",
            "status",
            "points",
            "actualRuns",
            "actualBucket",
            "createdAt",
            "scoredAt",
        )
        read_only_fields = fields
