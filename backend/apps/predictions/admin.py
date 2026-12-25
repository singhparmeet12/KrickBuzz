from django.contrib import admin

from .models import Prediction


@admin.register(Prediction)
class PredictionAdmin(admin.ModelAdmin):
    list_display = ("user", "match", "innings", "over_number", "bucket", "points", "status", "created_at")
    list_filter = ("match", "innings", "status", "bucket")
    search_fields = ("user__email", "user__name")
