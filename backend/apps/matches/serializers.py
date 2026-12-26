from rest_framework import serializers

from .models import Ball, Match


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
    resultSummary = serializers.CharField(source="result_summary", read_only=True)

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
            "resultSummary",
        )
        read_only_fields = fields


class BallSerializer(serializers.ModelSerializer):
    """Serializes persisted Ball records for GET /api/matches/:id/balls."""

    overNumber = serializers.IntegerField(source="over_number", read_only=True)
    ballNumber = serializers.IntegerField(source="ball_number", read_only=True)
    batterRuns = serializers.IntegerField(source="batter_runs", read_only=True)
    extraRuns = serializers.IntegerField(source="extra_runs", read_only=True)
    totalRuns = serializers.IntegerField(source="total_runs", read_only=True)
    extraType = serializers.CharField(source="extra_type", read_only=True, allow_null=True)
    isLegal = serializers.BooleanField(source="is_legal", read_only=True)
    isWicket = serializers.BooleanField(source="is_wicket", read_only=True)
    dismissalType = serializers.CharField(source="dismissal_type", read_only=True, allow_null=True)
    nonStriker = serializers.CharField(source="non_striker", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    commentary = serializers.SerializerMethodField()

    class Meta:
        model = Ball
        fields = (
            "seq",
            "innings",
            "overNumber",
            "ballNumber",
            "batterRuns",
            "extraRuns",
            "totalRuns",
            "extraType",
            "isLegal",
            "isWicket",
            "dismissalType",
            "striker",
            "nonStriker",
            "bowler",
            "createdAt",
            "commentary",
        )
        read_only_fields = fields

    def get_commentary(self, obj: Ball):
        comm = getattr(obj, "commentary", None)
        if comm is None or comm.status not in ("GENERATED", "FALLBACK"):
            return None
        return {
            "text": comm.text,
            "source": "ai" if comm.status == "GENERATED" else "fallback",
            "status": comm.status,
            "createdAt": comm.updated_at.isoformat(),
        }
