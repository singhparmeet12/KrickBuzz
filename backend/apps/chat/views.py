from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsFanOrAdmin
from apps.matches.models import Match

from .serializers import ChatMessageCreateSerializer, ChatMessageSerializer
from .services import (
    ChatMatchNotFoundError,
    ChatModerationRejectedError,
    ChatRateLimitExceededError,
    ChatServiceUnavailableError,
    ChatValidationError,
    list_chat_messages,
    post_chat_message,
)

DEFAULT_CHAT_HISTORY_LIMIT = 50
MAX_CHAT_HISTORY_LIMIT = 100


class MatchChatView(APIView):
    """
    GET  /api/matches/:id/chat — Public bounded history of accepted chat messages.
    POST /api/matches/:id/chat — Auth-only, rate-limited (5/10s), Gemini-moderated chat.
    """

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsFanOrAdmin()]
        return [AllowAny()]

    def get(self, request, match_id: str):
        if not Match.objects.filter(pk=match_id).exists():
            return Response(
                {"detail": f"Match '{match_id}' not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        raw_limit = request.query_params.get("limit", str(DEFAULT_CHAT_HISTORY_LIMIT))
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            return Response(
                {"detail": f"'limit' must be an integer between 1 and {MAX_CHAT_HISTORY_LIMIT}."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if limit < 1 or limit > MAX_CHAT_HISTORY_LIMIT:
            return Response(
                {"detail": f"'limit' must be an integer between 1 and {MAX_CHAT_HISTORY_LIMIT}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        messages = list_chat_messages(match_id, limit=limit)
        return Response(
            {
                "matchId": match_id,
                "messages": ChatMessageSerializer(messages, many=True).data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, match_id: str):
        serializer = ChatMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            message = post_chat_message(
                user=request.user,
                match_id=match_id,
                raw_text=serializer.validated_data["text"],
            )
        except ChatMatchNotFoundError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except ChatValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ChatRateLimitExceededError as exc:
            return Response(
                {
                    "error": "rate_limit_exceeded",
                    "detail": str(exc),
                    "retryAfter": exc.retry_after_seconds,
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(exc.retry_after_seconds)},
            )
        except ChatModerationRejectedError as exc:
            return Response(
                {
                    "error": "message_rejected",
                    "detail": "Your message violates the chat guidelines.",
                    "category": exc.category,
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except ChatServiceUnavailableError as exc:
            return Response(
                {
                    "error": "moderation_unavailable",
                    "detail": str(exc),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            ChatMessageSerializer(message).data,
            status=status.HTTP_201_CREATED,
        )
