from django.db.models import Case, IntegerField, Value, When
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAdminRole

from .models import Ball, Match
from .realtime import publish_delivery_event
from .serializers import BallSerializer, MatchSummarySerializer
from .services import MatchNotFoundError, MatchStateError, record_delivery


class MatchListView(APIView):
    """
    GET /api/matches — Lists available matches from the database.

    Places the featured 'demo' match first when present, and safely returns
    an empty list [] if no matches exist.
    """

    permission_classes = (AllowAny,)

    def get(self, request):
        matches = (
            Match.objects.all()
            .annotate(
                is_demo_priority=Case(
                    When(id="demo", then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                )
            )
            .order_by("is_demo_priority", "-updated_at", "id")
        )
        return Response(MatchSummarySerializer(matches, many=True).data)


class MatchBallsView(APIView):
    """
    GET /api/matches/:id/balls?since=<seq> — Historical/replay delivery feed.

    Returns every persisted ball with seq > since ordered ascending by seq.
    """

    permission_classes = (AllowAny,)

    def get(self, request, match_id: str):
        if not Match.objects.filter(pk=match_id).exists():
            return Response(
                {"detail": f"Match '{match_id}' not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        raw_since = request.query_params.get("since", "0")
        try:
            since = int(raw_since)
        except (TypeError, ValueError):
            return Response(
                {"detail": "'since' must be a non-negative integer."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if since < 0:
            return Response(
                {"detail": "'since' must be a non-negative integer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        qs = (
            Ball.objects.select_related("commentary")
            .filter(match_id=match_id, seq__gt=since)
            .order_by("seq")
        )

        raw_limit = request.query_params.get("limit")
        if raw_limit is not None:
            try:
                limit = int(raw_limit)
            except (TypeError, ValueError):
                return Response(
                    {"detail": "'limit' must be an integer between 1 and 1000."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if limit < 1 or limit > 1000:
                return Response(
                    {"detail": "'limit' must be an integer between 1 and 1000."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            qs = qs[:limit]

        return Response({"balls": BallSerializer(qs, many=True).data}, status=status.HTTP_200_OK)


class AdminSimulateView(APIView):
    """
    POST /api/matches/:id/simulate — Admin-only manual single-ball trigger.

    Requires valid JWT authentication and database-backed ADMIN role.
    Ignores any client-supplied scoring fields.
    """

    permission_classes = (IsAdminRole,)

    def post(self, request, match_id: str):
        try:
            event = record_delivery(match_id, on_persisted=publish_delivery_event)
        except MatchNotFoundError:
            return Response(
                {"detail": f"Match '{match_id}' not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except MatchStateError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )

        return Response(
            {
                "ball": event.ball_payload,
                "match": event.match_payload,
            },
            status=status.HTTP_201_CREATED,
        )
