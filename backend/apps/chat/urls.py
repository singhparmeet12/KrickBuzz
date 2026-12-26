from django.urls import path

from .views import MatchChatView

urlpatterns = [
    path(
        "matches/<str:match_id>/chat",
        MatchChatView.as_view(),
        name="match-chat",
    ),
]
