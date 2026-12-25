import uuid

from django.conf import settings
from django.db import models

from apps.matches.models import Match


class ChatMessage(models.Model):
    """
    Persisted fan chat message linked to an authenticated user and match.

    Abusive messages blocked by moderation return HTTP 422 and are NEVER stored.
    """

    class ModerationStatus(models.TextChoices):
        APPROVED = "APPROVED", "Approved (AI)"
        FALLBACK_APPROVED = "FALLBACK_APPROVED", "Approved (Fallback)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_messages",
    )
    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name="chat_messages",
    )
    text = models.TextField(max_length=500)
    moderation_status = models.CharField(
        max_length=20,
        choices=ModerationStatus.choices,
        default=ModerationStatus.APPROVED,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "chat_messages"
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["match", "created_at"], name="idx_chat_match_created"),
            models.Index(fields=["user", "created_at"], name="idx_chat_user_created"),
        ]

    def __str__(self) -> str:
        return f"{self.match_id} | {self.user.name}: {self.text[:40]}"
