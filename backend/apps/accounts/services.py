"""Authentication and user registration business logic."""

from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework_simplejwt.tokens import RefreshToken

from .models import User

# Dummy hash used when an email is not found to reduce timing differences
# between unknown-email and wrong-password login attempts.
_DUMMY_PASSWORD_HASH = make_password("timing-defense-placeholder-not-a-real-password")


def issue_access_token(user: User) -> str:
    """Issue a signed HS256 SimpleJWT access token bound to the database user ID."""
    refresh = RefreshToken.for_user(user)
    return str(refresh.access_token)


def register_fan(*, email: str, password: str, name: str) -> tuple[User, str]:
    """
    Create a new FAN account with a bcrypt-hashed password and return (user, token).

    Always forces role=User.Role.FAN regardless of any external input.
    """
    normalized_email = email.strip().lower()
    try:
        user = User.objects.create_user(
            email=normalized_email,
            password=password,
            name=name.strip(),
            role=User.Role.FAN,
            is_staff=False,
            is_superuser=False,
        )
    except IntegrityError as exc:
        raise ValidationError(
            {"email": ["An account with this email already exists."]}
        ) from exc

    return user, issue_access_token(user)


def authenticate_user(*, email: str, password: str) -> tuple[User, str]:
    """
    Authenticate by normalized email and password.

    Raises a generic AuthenticationFailed error (HTTP 401) for unknown emails,
    inactive accounts, or wrong passwords so attackers cannot enumerate emails.
    """
    normalized_email = email.strip().lower()
    user = User.objects.filter(email=normalized_email).first()

    if user is None:
        # Run a dummy password verification to keep response timing similar.
        check_password(password, _DUMMY_PASSWORD_HASH)
        raise AuthenticationFailed("Invalid email or password.")

    if not user.is_active or not user.check_password(password):
        raise AuthenticationFailed("Invalid email or password.")

    return user, issue_access_token(user)
