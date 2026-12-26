from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAuthenticatedUser

from .serializers import LoginSerializer, SignupSerializer, UserPublicSerializer
from .services import authenticate_user, register_fan


class SignupView(APIView):
    """POST /api/auth/signup — Public FAN registration."""

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user, token = register_fan(
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
            name=serializer.validated_data["name"],
        )
        return Response(
            {
                "token": token,
                "user": UserPublicSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    """POST /api/auth/login — Email/password login returning Bearer JWT."""

    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            user, token = authenticate_user(
                email=serializer.validated_data["email"],
                password=serializer.validated_data["password"],
            )
        except AuthenticationFailed as exc:
            # Explicit 401 keeps stale-token resilience (no auth classes) while
            # matching HTTP semantics instead of DRF's default 403 coercion.
            return Response(
                {"detail": str(exc.detail)},
                status=status.HTTP_401_UNAUTHORIZED,
                headers={"WWW-Authenticate": "Bearer"},
            )
        return Response(
            {
                "token": token,
                "user": UserPublicSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )


class MeView(APIView):
    """GET /api/auth/me — Returns the authenticated user's public profile."""

    permission_classes = (IsAuthenticatedUser,)

    def get(self, request):
        return Response(
            {"user": UserPublicSerializer(request.user).data},
            status=status.HTTP_200_OK,
        )
