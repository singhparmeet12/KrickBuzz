from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import AskQuestionSerializer
from .services import (
    AskMatchNotFoundError,
    AskServiceUnavailableError,
    AskValidationError,
    ask_the_match,
)


class AskTheMatchView(APIView):
    """
    POST /api/matches/:id/ask — Public DB-grounded match Q&A endpoint.

    Never accepts client-supplied scores/context. Returns HTTP 503 if Gemini
    is unavailable rather than fabricating answers.
    """

    permission_classes = (AllowAny,)

    def post(self, request, match_id: str):
        serializer = AskQuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            answer = ask_the_match(
                match_id=match_id,
                raw_question=serializer.validated_data["question"],
            )
        except AskMatchNotFoundError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except AskValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except AskServiceUnavailableError as exc:
            return Response(
                {
                    "error": "ask_unavailable",
                    "detail": str(exc),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response({"answer": answer}, status=status.HTTP_200_OK)
