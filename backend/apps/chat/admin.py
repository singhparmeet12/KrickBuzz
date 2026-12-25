from django.contrib import admin

from .models import ChatMessage


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("match", "user", "moderation_status", "text", "created_at")
    list_filter = ("match", "moderation_status")
    search_fields = ("text", "user__email", "user__name")
