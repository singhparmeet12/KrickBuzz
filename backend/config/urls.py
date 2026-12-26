"""
URL configuration for Krikbuzz Live backend.

Phase 1 wired Django admin and /api/health.
Phase 2 adds /api/auth/* and /api/matches.
Phase 3 adds /api/matches/:id/balls and /api/matches/:id/simulate.
Phase 5 adds /api/matches/:id/predictions and /api/matches/:id/leaderboard.
Phase 6 adds /api/matches/:id/chat.
Phase 7 adds /api/matches/:id/ask.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.core.urls")),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/", include("apps.matches.urls")),
    path("api/", include("apps.predictions.urls")),
    path("api/", include("apps.chat.urls")),
    path("api/", include("apps.ai.urls")),
]
