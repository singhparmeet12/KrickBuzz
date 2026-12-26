"""
Secure management command to bootstrap the initial ADMIN user.

No public HTTP endpoint exists for creating ADMIN accounts. Operators must:
1. Set ADMIN_BOOTSTRAP_SECRET (>= 16 characters) in the environment.
2. Provide the matching secret via --secret, ADMIN_BOOTSTRAP_SECRET_CONFIRM,
   or interactive hidden prompt.
3. Supply email, name, and password via flags/env vars or interactive prompts.

Refuses to run if an ADMIN account already exists, preventing accidental
creation of multiple bootstrap administrators.
"""

import getpass
import hmac
import os

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

from apps.accounts.models import User

MIN_SECRET_LENGTH = 16


class Command(BaseCommand):
    help = "Securely bootstrap the initial ADMIN account using ADMIN_BOOTSTRAP_SECRET."

    def add_arguments(self, parser):
        parser.add_argument(
            "--email",
            type=str,
            help="Administrator email (defaults to BOOTSTRAP_ADMIN_EMAIL env var).",
        )
        parser.add_argument(
            "--name",
            type=str,
            help="Administrator display name (defaults to BOOTSTRAP_ADMIN_NAME env var).",
        )
        parser.add_argument(
            "--secret",
            type=str,
            help=(
                "Bootstrap secret confirmation matching ADMIN_BOOTSTRAP_SECRET "
                "(prefer ADMIN_BOOTSTRAP_SECRET_CONFIRM env var or interactive prompt)."
            ),
        )

    def handle(self, *args, **options):
        expected_secret = getattr(settings, "ADMIN_BOOTSTRAP_SECRET", "").strip()
        if len(expected_secret) < MIN_SECRET_LENGTH:
            raise CommandError(
                f"ADMIN_BOOTSTRAP_SECRET must be set and at least {MIN_SECRET_LENGTH} characters long."
            )

        provided_secret = (
            options.get("secret")
            or os.getenv("ADMIN_BOOTSTRAP_SECRET_CONFIRM")
            or ""
        ).strip()
        if not provided_secret:
            provided_secret = getpass.getpass("Enter ADMIN_BOOTSTRAP_SECRET: ").strip()

        if not hmac.compare_digest(provided_secret.encode("utf-8"), expected_secret.encode("utf-8")):
            raise CommandError("Invalid bootstrap secret.")

        with transaction.atomic():
            if User.objects.filter(role=User.Role.ADMIN).exists():
                raise CommandError(
                    "Bootstrap aborted: an ADMIN user already exists."
                )

            email = (
                options.get("email")
                or os.getenv("BOOTSTRAP_ADMIN_EMAIL")
                or ""
            ).strip().lower()
            if not email:
                email = input("Admin email: ").strip().lower()

            try:
                validate_email(email)
            except ValidationError as exc:
                raise CommandError("A valid email address is required.") from exc

            if User.objects.filter(email=email).exists():
                raise CommandError("A user with that email already exists.")

            name = (
                options.get("name")
                or os.getenv("BOOTSTRAP_ADMIN_NAME")
                or ""
            ).strip()
            if not name:
                name = input("Admin name: ").strip()
            if not name:
                raise CommandError("Admin name cannot be blank.")

            password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
            if not password:
                password = getpass.getpass("Admin password: ")
                confirm = getpass.getpass("Confirm admin password: ")
                if password != confirm:
                    raise CommandError("Passwords do not match.")

            if not password or not password.strip():
                raise CommandError("Admin password cannot be blank.")

            try:
                validate_password(password)
            except ValidationError as exc:
                raise CommandError(f"Invalid admin password: {' '.join(exc.messages)}") from exc

            admin_user = User.objects.create_superuser(
                email=email,
                password=password,
                name=name,
            )

        self.stdout.write(
            self.style.SUCCESS(f"Bootstrap ADMIN account created: {admin_user.email}")
        )
