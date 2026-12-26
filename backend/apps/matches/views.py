from django.db.models import Case, IntegerField, Value, When
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Match
from .serializers import MatchSummarySerializer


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
