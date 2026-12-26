from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAuthenticatedUser
from apps.matches.models import Match

from .serializers import PredictionCreateSerializer, PredictionSerializer
from .services import (
    DuplicatePredictionError,
    InvalidPredictionError,
    PredictionLockedError,
    PredictionMatchNotFoundError,
    get_leaderboard,
    submit_prediction,
)


class PredictionCreateView(APIView):
    """
    POST /api/matches/:id/predictions — Submit an over prediction.

    Requires authenticated FAN or ADMIN user. Enforces server-side over
    locking and uniqueness inside a Match-row-locked transaction.
    """

    permission_classes = (IsAuthenticatedUser,)

    def post(self, request, match_id: str):
        serializer = PredictionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            prediction = submit_prediction(
                user=request.user,
                match_id=match_id,
                innings=serializer.validated_data["innings"],
                over_number=serializer.validated_data["over"],
                bucket=serializer.validated_data["bucket"],
            )
        except PredictionMatchNotFoundError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except InvalidPredictionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except (PredictionLockedError, DuplicatePredictionError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        return Response(
            PredictionSerializer(prediction).data,
            status=status.HTTP_201_CREATED,
        )


class MatchLeaderboardView(APIView):
    """
    GET /api/matches/:id/leaderboard — Public persisted prediction leaderboard.

    Never exposes private user fields (email, password hash, JWT, role).
    """

    permission_classes = (AllowAny,)

    def get(self, request, match_id: str):
        if not Match.objects.filter(pk=match_id).exists():
            return Response(
                {"detail": f"Match '{match_id}' not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        rankings = get_leaderboard(match_id)
        return Response(
            {
                "matchId": match_id,
                "rankings": rankings,
            },
            status=status.HTTP_200_OK,
        )
