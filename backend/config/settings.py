"""
Django settings for Krikbuzz Live backend.

All secrets and environment-specific configuration are read from environment
variables (or a local .env file during development). Never commit real secrets.
"""

from datetime import timedelta
from pathlib import Path
import os
import sys

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load backend/.env first, then repository-root .env if present.
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")

# ---------------------------------------------------------------------------
# Core Django Settings
# ---------------------------------------------------------------------------
_DEV_FALLBACK_SECRET = "dev-only-insecure-secret-key-change-in-production"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", _DEV_FALLBACK_SECRET)
DEBUG = os.getenv("DJANGO_DEBUG", "true").lower() in ("1", "true", "yes")

ALLOWED_HOSTS = [
    h.strip()
    for h in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if h.strip()
]
_render_host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)

# Detect test execution so local tests never accidentally depend on remote services.
TESTING = "test" in sys.argv

if not DEBUG and not TESTING:
    if SECRET_KEY == _DEV_FALLBACK_SECRET or len(SECRET_KEY) < 32:
        raise RuntimeError(
            "DJANGO_SECRET_KEY must be set to a unique value of at least 32 characters when DJANGO_DEBUG is false."
        )

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    # Daphne must be listed before django.contrib.staticfiles so runserver
    # uses the ASGI server with native WebSocket support.
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party packages
    "rest_framework",
    "corsheaders",
    "channels",
    # Krikbuzz Live apps (separated by domain responsibility)
    "apps.core",
    "apps.accounts",
    "apps.matches",
    "apps.predictions",
    "apps.chat",
    "apps.ai",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ---------------------------------------------------------------------------
# Database (PostgreSQL / Neon primary; SQLite fallback for local dev/test)
# ---------------------------------------------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
DB_CONN_MAX_AGE = int(os.getenv("DB_CONN_MAX_AGE", "600"))

if DATABASE_URL and not (TESTING and os.getenv("USE_POSTGRES_FOR_TESTS", "").lower() != "true"):
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=DB_CONN_MAX_AGE,
            conn_health_checks=True,
        )
    }
else:
    if not DEBUG and not TESTING:
        raise RuntimeError(
            "DATABASE_URL must be set to a PostgreSQL connection string when DJANGO_DEBUG is false."
        )
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Authentication & Password Hashing
# ---------------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"

# Use bcrypt as the primary password hasher (SHA-256 pre-hash safely handles
# passwords longer than bcrypt's 72-byte input limit).
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
]

# ---------------------------------------------------------------------------
# Django REST Framework & Simple JWT
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.AllowAny",
    ),
    "DEFAULT_RENDERER_CLASSES": (
        "rest_framework.renderers.JSONRenderer",
    ),
    "DEFAULT_PARSER_CLASSES": (
        "rest_framework.parsers.JSONParser",
    ),
}

JWT_SECRET = os.getenv("JWT_SECRET", SECRET_KEY)
JWT_ACCESS_TTL_MINUTES = int(os.getenv("JWT_ACCESS_TTL_MINUTES", "60"))
JWT_REFRESH_TTL_DAYS = int(os.getenv("JWT_REFRESH_TTL_DAYS", "7"))

if not DEBUG and not TESTING and len(JWT_SECRET) < 32:
    raise RuntimeError(
        "JWT_SECRET must be at least 32 characters when DJANGO_DEBUG is false."
    )

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=JWT_ACCESS_TTL_MINUTES),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=JWT_REFRESH_TTL_DAYS),
    "SIGNING_KEY": JWT_SECRET,
    "ALGORITHM": "HS256",
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

# ---------------------------------------------------------------------------
# Realtime Infrastructure (Django Channels + Redis)
# ---------------------------------------------------------------------------
REDIS_URL = os.getenv("REDIS_URL", "").strip()

if REDIS_URL and not TESTING:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [REDIS_URL],
                "capacity": 1500,
                "expiry": 60,
            },
        },
    }
else:
    if not DEBUG and not TESTING:
        raise RuntimeError(
            "REDIS_URL must be configured when DJANGO_DEBUG is false (InMemoryChannelLayer is disabled in production)."
        )
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        },
    }

# ---------------------------------------------------------------------------
# CORS & Security
# ---------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]
CORS_ALLOW_CREDENTIALS = True

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CSRF_TRUSTED_ORIGINS", os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000")).split(",")
    if origin.strip()
]

# Request body size limit (1 MB) to prevent abuse.
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024

# Baseline HTTP security headers (TLS proxy header active behind Render/reverse proxy).
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
if not DEBUG and not TESTING:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = os.getenv("DJANGO_SECURE_SSL_REDIRECT", "false").lower() in ("1", "true", "yes")
    SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_SECURE_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

# ---------------------------------------------------------------------------
# Internationalization & Static Files
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# ---------------------------------------------------------------------------
# Domain Configuration (Simulator, AI, Admin Bootstrap)
# ---------------------------------------------------------------------------
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
ADMIN_BOOTSTRAP_SECRET = os.getenv("ADMIN_BOOTSTRAP_SECRET", "")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT_MS = int(os.getenv("GEMINI_TIMEOUT_MS", "15000"))

COMMENTARY_MAX_RETRIES = int(os.getenv("COMMENTARY_MAX_RETRIES", "3"))
COMMENTARY_WORKER_POLL_SECONDS = float(os.getenv("COMMENTARY_WORKER_POLL_SECONDS", "1.0"))
COMMENTARY_ALLOW_FALLBACK = os.getenv("COMMENTARY_ALLOW_FALLBACK", "true").lower() in ("1", "true", "yes")
COMMENTARY_MIN_INTERVAL_SECONDS = float(os.getenv("COMMENTARY_MIN_INTERVAL_SECONDS", "6.0"))
COMMENTARY_RATE_LIMIT_COOLDOWN_SECONDS = float(os.getenv("COMMENTARY_RATE_LIMIT_COOLDOWN_SECONDS", "30.0"))
ASK_MAX_QUESTION_LENGTH = int(os.getenv("ASK_MAX_QUESTION_LENGTH", "300"))

CHAT_MAX_LENGTH = int(os.getenv("CHAT_MAX_LENGTH", "500"))
CHAT_RATE_LIMIT_MAX_MESSAGES = int(os.getenv("CHAT_RATE_LIMIT_MAX_MESSAGES", "5"))
CHAT_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("CHAT_RATE_LIMIT_WINDOW_SECONDS", "10"))

SIMULATOR_MATCH_ID = os.getenv("SIMULATOR_MATCH_ID", "demo")
SIMULATOR_INTERVAL_SECONDS = float(os.getenv("SIMULATOR_INTERVAL_SECONDS", "2.5"))

# ---------------------------------------------------------------------------
# Structured Logging (never log secrets, tokens, or raw passwords)
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "[{asctime}] {levelname} {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.getenv("LOG_LEVEL", "INFO"),
    },
}
