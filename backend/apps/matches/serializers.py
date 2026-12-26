from rest_framework import serializers

from .models import Match


class MatchSummarySerializer(serializers.ModelSerializer):
    """
    Serializes real database Match records for GET /api/matches.

    Uses camelCase field names to align with the frontend and API contract.
    All derived fields (oversDisplay, runRate, requiredRunRate) are computed
    dynamically from persisted database columns.
    """

    battingTeam = serializers.CharField(source="batting_team", read_only=True)
    bowlingTeam = serializers.CharField(source="bowling_team", read_only=True)
    currentInnings = serializers.IntegerField(source="current_innings", read_only=True)
    totalRuns = serializers.IntegerField(source="total_runs", read_only=True)
    totalWickets = serializers.IntegerField(source="total_wickets", read_only=True)
    oversDisplay = serializers.CharField(source="overs_display", read_only=True)
    runRate = serializers.FloatField(source="run_rate", read_only=True)
    requiredRunRate = serializers.FloatField(source="required_run_rate", read_only=True, allow_null=True)
    targetRuns = serializers.IntegerField(source="target_runs", read_only=True, allow_null=True)
    oversLimit = serializers.IntegerField(source="overs_limit", read_only=True)
    lastSeq = serializers.IntegerField(source="last_seq", read_only=True)

    class Meta:
        model = Match
        fields = (
            "id",
            "name",
            "status",
            "battingTeam",
            "bowlingTeam",
            "currentInnings",
            "totalRuns",
            "totalWickets",
            "oversDisplay",
            "runRate",
            "requiredRunRate",
            "targetRuns",
            "oversLimit",
            "lastSeq",
        )
        read_only_fields = fields
