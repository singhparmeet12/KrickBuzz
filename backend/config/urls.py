"""
URL configuration for Krikbuzz Live backend.

Phase 1 wired Django admin and /api/health.
Phase 2 adds /api/auth/* and /api/matches.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.core.urls")),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/", include("apps.matches.urls")),
]
