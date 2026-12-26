from rest_framework import serializers

from apps.chat.models import ChatMessage


class ChatMessageCreateSerializer(serializers.Serializer):
    """
    Validates POST /api/matches/:id/chat input.

    Any client-supplied userId, role, moderationStatus, or createdAt fields are
    intentionally excluded so the server remains the sole authority.
    """

    text = serializers.CharField(
        required=True,
        allow_blank=True,
        trim_whitespace=False,
    )


class ChatMessageSerializer(serializers.ModelSerializer):
    """Public representation of an accepted chat message (no private user data)."""

    id = serializers.CharField(read_only=True)
    matchId = serializers.CharField(source="match_id", read_only=True)
    displayName = serializers.CharField(source="user.name", read_only=True)
    moderationStatus = serializers.CharField(source="moderation_status", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = ChatMessage
        fields = (
            "id",
            "matchId",
            "displayName",
            "text",
            "moderationStatus",
            "createdAt",
        )
        read_only_fields = fields
