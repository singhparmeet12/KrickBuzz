from django.urls import path

from .views import AskTheMatchView

urlpatterns = [
    path(
        "matches/<str:match_id>/ask",
        AskTheMatchView.as_view(),
        name="match-ask",
    ),
]
