from django.urls import path

from .views import MatchLeaderboardView, PredictionCreateView

urlpatterns = [
    path(
        "matches/<str:match_id>/predictions",
        PredictionCreateView.as_view(),
        name="match-predictions",
    ),
    path(
        "matches/<str:match_id>/leaderboard",
        MatchLeaderboardView.as_view(),
        name="match-leaderboard",
    ),
]
