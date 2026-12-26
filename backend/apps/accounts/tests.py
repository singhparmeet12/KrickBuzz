from datetime import timedelta
from io import StringIO
import os
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import include, path
import jwt
from rest_framework import status
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken

from apps.core.permissions import IsAdminRole, IsAuthenticatedUser

from .models import User


class _DummyAdminOnlyView(APIView):
    """Test-only view used to verify IsAdminRole without adding unrequested routes."""

    permission_classes = (IsAdminRole,)

    def post(self, request):
        return Response({"ok": True, "role": request.user.role})


class _DummyProtectedView(APIView):
    """Test-only view used to verify IsAuthenticatedUser."""

    permission_classes = (IsAuthenticatedUser,)

    def get(self, request):
        return Response({"ok": True, "user_id": str(request.user.id)})


urlpatterns = [
    path("api/", include("apps.core.urls")),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/", include("apps.matches.urls")),
    path("api/_test/admin-only", _DummyAdminOnlyView.as_view()),
    path("api/_test/protected", _DummyProtectedView.as_view()),
]


class AuthenticationAPITests(TestCase):
    """Tests POST /api/auth/signup, POST /api/auth/login, GET /api/auth/me, and JWT handling."""

    def setUp(self):
        self.client = APIClient()
        self.signup_url = "/api/auth/signup"
        self.login_url = "/api/auth/login"
        self.me_url = "/api/auth/me"
        self.valid_signup = {
            "email": "fan@example.com",
            "password": "StrongPassword123!",
            "name": "Test Fan",
        }

    def test_successful_signup_returns_token_and_fan_user(self):
        res = self.client.post(self.signup_url, self.valid_signup, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn("token", res.data)
        self.assertTrue(isinstance(res.data["token"], str) and len(res.data["token"]) > 20)

        user_data = res.data["user"]
        self.assertEqual(user_data["email"], "fan@example.com")
        self.assertEqual(user_data["name"], "Test Fan")
        self.assertEqual(user_data["role"], "FAN")
        self.assertIn("id", user_data)
        self.assertNotIn("password", user_data)
        self.assertNotIn("passwordHash", user_data)
        self.assertNotIn("password_hash", user_data)

        db_user = User.objects.get(email="fan@example.com")
        self.assertTrue(db_user.password.startswith("bcrypt_sha256$"))
        self.assertTrue(db_user.check_password("StrongPassword123!"))

    def test_signup_normalizes_email_and_name(self):
        res = self.client.post(
            self.signup_url,
            {
                "email": "  Mixed.Case@Example.COM ",
                "password": "StrongPassword123!",
                "name": "  Rohit Fan  ",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["user"]["email"], "mixed.case@example.com")
        self.assertEqual(res.data["user"]["name"], "Rohit Fan")

    def test_signup_ignores_submitted_admin_role_and_flags(self):
        res = self.client.post(
            self.signup_url,
            {
                **self.valid_signup,
                "role": "ADMIN",
                "is_staff": True,
                "is_superuser": True,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["user"]["role"], "FAN")

        db_user = User.objects.get(email="fan@example.com")
        self.assertEqual(db_user.role, User.Role.FAN)
        self.assertFalse(db_user.is_staff)
        self.assertFalse(db_user.is_superuser)

    def test_duplicate_email_rejected_case_insensitively(self):
        self.client.post(self.signup_url, self.valid_signup, format="json")
        res = self.client.post(
            self.signup_url,
            {
                "email": "FAN@EXAMPLE.COM",
                "password": "AnotherStrongPassword1!",
                "name": "Duplicate Fan",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", res.data)

    def test_signup_missing_required_fields_rejected(self):
        for field in ("email", "password", "name"):
            payload = dict(self.valid_signup)
            payload.pop(field)
            res = self.client.post(self.signup_url, payload, format="json")
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, msg=f"Missing {field}")

    def test_signup_short_or_blank_password_rejected(self):
        for bad_password in ("1234", "        "):
            res = self.client.post(
                self.signup_url,
                {**self.valid_signup, "password": bad_password},
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("password", res.data)

    def test_successful_login_normalizes_email_and_omits_hash(self):
        self.client.post(self.signup_url, self.valid_signup, format="json")
        res = self.client.post(
            self.login_url,
            {"email": "  FAN@Example.COM ", "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("token", res.data)
        self.assertEqual(res.data["user"]["email"], "fan@example.com")
        self.assertEqual(res.data["user"]["role"], "FAN")
        self.assertNotIn("password", res.data["user"])

    def test_login_invalid_password_and_unknown_email_return_identical_401(self):
        self.client.post(self.signup_url, self.valid_signup, format="json")

        wrong_pw = self.client.post(
            self.login_url,
            {"email": "fan@example.com", "password": "WrongPassword!"},
            format="json",
        )
        unknown_email = self.client.post(
            self.login_url,
            {"email": "nobody@example.com", "password": "WrongPassword!"},
            format="json",
        )

        self.assertEqual(wrong_pw.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(unknown_email.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(wrong_pw.data, unknown_email.data)

    def test_login_missing_fields_rejected(self):
        res = self.client.post(self.login_url, {"email": "fan@example.com"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_jwt_authenticates_protected_endpoint(self):
        signup = self.client.post(self.signup_url, self.valid_signup, format="json")
        token = signup.data["token"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        res = self.client.get(self.me_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["user"]["email"], "fan@example.com")
        self.assertNotIn("password", res.data["user"])

    def test_invalid_and_expired_jwt_rejected(self):
        user = User.objects.create_user(
            email="expired@example.com",
            password="StrongPassword123!",
            name="Expired User",
        )
        expired_token = AccessToken.for_user(user)
        expired_token.set_exp(lifetime=timedelta(seconds=-10))

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(expired_token)}")
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.credentials(HTTP_AUTHORIZATION="Bearer not.a.valid.jwt")
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_stale_bearer_header_does_not_block_login_or_signup(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid-stale-token")
        signup = self.client.post(self.signup_url, self.valid_signup, format="json")
        self.assertEqual(signup.status_code, status.HTTP_201_CREATED)

        login = self.client.post(
            self.login_url,
            {"email": "fan@example.com", "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)


@override_settings(ROOT_URLCONF=__name__)
class RBACPermissionTests(TestCase):
    """Tests database-backed FAN/ADMIN/Anonymous access control."""

    def setUp(self):
        self.client = APIClient()
        self.fan = User.objects.create_user(
            email="fan@rbac.test",
            password="StrongPassword123!",
            name="Fan User",
            role=User.Role.FAN,
        )
        self.admin = User.objects.create_superuser(
            email="admin@rbac.test",
            password="StrongAdminPassword123!",
            name="Admin User",
        )

    def test_anonymous_denied_protected_and_admin_routes(self):
        self.assertEqual(
            self.client.get("/api/_test/protected").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.post("/api/_test/admin-only").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_fan_allowed_protected_but_denied_admin_route(self):
        token = str(AccessToken.for_user(self.fan))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        self.assertEqual(
            self.client.get("/api/_test/protected").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post("/api/_test/admin-only").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_admin_allowed_admin_route(self):
        token = str(AccessToken.for_user(self.admin))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        res = self.client.post("/api/_test/admin-only")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["role"], "ADMIN")

    def test_forged_role_claim_in_jwt_does_not_grant_admin_privileges(self):
        # Even if a token somehow carried role="ADMIN", IsAdminRole checks the DB user.
        token = AccessToken.for_user(self.fan)
        token["role"] = "ADMIN"
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(token)}")

        res = self.client.post(
            "/api/_test/admin-only",
            {"role": "ADMIN"},
            format="json",
            HTTP_X_USER_ROLE="ADMIN",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Tampering with token signature outside the server must fail with 401.
        bad_signed = jwt.encode(
            {"user_id": str(self.fan.id), "role": "ADMIN", "token_type": "access"},
            "wrong-signing-key-padded-to-more-than-32-bytes",
            algorithm="HS256",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {bad_signed}")
        self.assertEqual(
            self.client.post("/api/_test/admin-only").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )


class AdminBootstrapCommandTests(TestCase):
    """Tests secure CLI admin bootstrap command and duplicate protection."""

    @override_settings(ADMIN_BOOTSTRAP_SECRET="super-secret-bootstrap-value-2026")
    def test_bootstrap_creates_single_admin_and_rejects_second_run(self):
        env = {
            "ADMIN_BOOTSTRAP_SECRET_CONFIRM": "super-secret-bootstrap-value-2026",
            "BOOTSTRAP_ADMIN_EMAIL": "boss@krikbuzz.live",
            "BOOTSTRAP_ADMIN_NAME": "Match Admin",
            "BOOTSTRAP_ADMIN_PASSWORD": "AdminStrongPassword123!",
        }
        out = StringIO()
        with patch.dict(os.environ, env, clear=False):
            call_command("bootstrap_admin", stdout=out)

        admin_user = User.objects.get(email="boss@krikbuzz.live")
        self.assertEqual(admin_user.role, User.Role.ADMIN)
        self.assertTrue(admin_user.is_staff)
        self.assertTrue(admin_user.is_superuser)
        self.assertTrue(admin_user.password.startswith("bcrypt_sha256$"))

        # Second invocation must abort because an ADMIN already exists.
        with patch.dict(
            os.environ,
            {**env, "BOOTSTRAP_ADMIN_EMAIL": "second@krikbuzz.live"},
            clear=False,
        ):
            with self.assertRaises(CommandError):
                call_command("bootstrap_admin", stdout=StringIO())

    @override_settings(ADMIN_BOOTSTRAP_SECRET="super-secret-bootstrap-value-2026")
    def test_bootstrap_rejects_invalid_secret(self):
        with patch.dict(
            os.environ,
            {"ADMIN_BOOTSTRAP_SECRET_CONFIRM": "wrong-secret"},
            clear=False,
        ):
            with self.assertRaises(CommandError):
                call_command("bootstrap_admin", stdout=StringIO())

    @override_settings(ADMIN_BOOTSTRAP_SECRET="")
    def test_bootstrap_requires_configured_secret(self):
        with self.assertRaises(CommandError):
            call_command("bootstrap_admin", stdout=StringIO())
