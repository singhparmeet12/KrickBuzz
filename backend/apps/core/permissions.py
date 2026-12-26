"""Reusable DRF permission classes enforcing database-backed RBAC."""

from rest_framework.permissions import BasePermission

from apps.accounts.models import User


class IsAuthenticatedUser(BasePermission):
    """Allows access only to authenticated, active database users."""

    message = "Authentication credentials were not provided or are invalid."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        return bool(user and user.is_authenticated and user.is_active)


class IsAdminRole(BasePermission):
    """
    Allows access only to authenticated, active users with role='ADMIN'.

    Always reads `request.user.role` from the database user resolved by
    SimpleJWT — never trusts role fields in request bodies or client headers.
    """

    message = "Admin privileges are required."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == User.Role.ADMIN
        )


class IsFanOrAdmin(BasePermission):
    """Allows access to authenticated users with either FAN or ADMIN role."""

    message = "Valid user role is required."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role in (User.Role.FAN, User.Role.ADMIN)
        )
