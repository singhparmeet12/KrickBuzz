from rest_framework import serializers


class AskQuestionSerializer(serializers.Serializer):
    """
    Validates POST /api/matches/:id/ask input.

    Any client-supplied match context, scores, or statistics are intentionally
    excluded so answers remain strictly grounded in PostgreSQL data.
    """

    question = serializers.CharField(
        required=True,
        allow_blank=True,
        trim_whitespace=False,
    )
