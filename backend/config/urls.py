"""
URL configuration for Krikbuzz Live backend.

Phase 1 wires Django admin and the health check endpoint (/api/health).
Phases 2-7 register domain endpoints under the exact API contract routes.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.core.urls")),
]
