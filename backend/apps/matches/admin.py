from django.contrib import admin

from .models import AICommentary, Ball, Match


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "status", "batting_team", "total_runs", "total_wickets", "legal_balls", "last_seq")
    list_filter = ("status", "current_innings")
    search_fields = ("id", "name", "team_a", "team_b")


@admin.register(Ball)
class BallAdmin(admin.ModelAdmin):
    list_display = ("match", "seq", "innings", "over_number", "ball_number", "total_runs", "extra_type", "is_legal", "is_wicket")
    list_filter = ("match", "innings", "is_legal", "is_wicket", "extra_type")
    search_fields = ("striker", "bowler")


@admin.register(AICommentary)
class AICommentaryAdmin(admin.ModelAdmin):
    list_display = ("ball", "status", "model_name", "retry_count", "updated_at")
    list_filter = ("status",)
