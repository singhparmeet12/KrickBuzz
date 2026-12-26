from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import User


class UserPublicSerializer(serializers.ModelSerializer):
    """Safe public representation of a user. Never exposes password hashes or admin flags."""

    id = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ("id", "name", "email", "role")
        read_only_fields = fields


class SignupSerializer(serializers.Serializer):
    """
    Validates public fan registration input.

    Any submitted `role`, `is_staff`, or `is_superuser` field is intentionally
    not declared here so public registration can never escalate privileges.
    """

    email = serializers.EmailField(required=True, max_length=254)
    password = serializers.CharField(
        required=True,
        write_only=True,
        trim_whitespace=False,
        max_length=128,
    )
    name = serializers.CharField(required=True, max_length=120)

    def validate_email(self, value: str) -> str:
        normalized = value.strip().lower()
        if User.objects.filter(email=normalized).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return normalized

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Name cannot be blank.")
        return cleaned

    def validate_password(self, value: str) -> str:
        if not value or not value.strip():
            raise serializers.ValidationError("Password cannot be blank.")
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages)) from exc
        return value


class LoginSerializer(serializers.Serializer):
    """Validates email/password login payload."""

    email = serializers.EmailField(required=True, max_length=254)
    password = serializers.CharField(
        required=True,
        write_only=True,
        trim_whitespace=False,
        max_length=128,
    )

    def validate_email(self, value: str) -> str:
        return value.strip().lower()
