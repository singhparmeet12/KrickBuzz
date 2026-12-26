from django.urls import path

from .views import AdminSimulateView, MatchBallsView, MatchListView

urlpatterns = [
    path("matches", MatchListView.as_view(), name="match-list"),
    path("matches/<str:match_id>/balls", MatchBallsView.as_view(), name="match-balls"),
    path("matches/<str:match_id>/simulate", AdminSimulateView.as_view(), name="match-simulate"),
]
