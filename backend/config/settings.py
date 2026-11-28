"""
Django settings for the I-ODSS backend.

Secrets and machine-specific values (secret key, database password, ...)
are NOT written here. They are read from environment variables, which are
loaded from backend/.env during local development. See .env.example.
"""
import hashlib
import os
import urllib.parse
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load backend/.env (if it exists) into os.environ.
load_dotenv(BASE_DIR / ".env")

IS_VERCEL = os.environ.get("VERCEL") == "1" or bool(os.environ.get("VERCEL_ENV"))


def env(name, default=None):
    """Read an environment variable, failing loudly if a required one is missing."""
    value = os.environ.get(name, default)
    if value is None:
        raise ImproperlyConfigured(
            f"Missing environment variable '{name}'. Copy backend/.env.example "
            f"to backend/.env and fill it in."
        )
    return value


def _vercel_fallback_secret():
    seed = "|".join([
        os.environ.get("VERCEL_PROJECT_ID", "iodss"),
        os.environ.get("VERCEL_GIT_REPO_SLUG", "iodss"),
        os.environ.get("VERCEL_ORG_ID", "vercel"),
    ])
    return hashlib.sha256(seed.encode()).hexdigest()


SECRET_KEY = env("DJANGO_SECRET_KEY", _vercel_fallback_secret() if IS_VERCEL else None)
DEBUG = env("DJANGO_DEBUG", "False").lower() == "true"
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

# The React dev server (Vite, port 5173) forwards /api requests to Django.
# Its address must be trusted for CSRF protection to accept those requests.
CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()
]

# On Render, the public address (e.g. iodss.onrender.com) is provided automatically.
RENDER_HOST = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
if RENDER_HOST:
    ALLOWED_HOSTS.append(RENDER_HOST)
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_HOST}")

# On Vercel, preview and production hostnames are injected automatically.
for _vercel_host in (os.environ.get("VERCEL_URL"), os.environ.get("VERCEL_PROJECT_PRODUCTION_URL")):
    if _vercel_host:
        _host = _vercel_host.replace("https://", "").replace("http://", "").strip("/")
        if _host not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(_host)
        _origin = f"https://{_host}"
        if _origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_origin)
if IS_VERCEL and ".vercel.app" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(".vercel.app")

SESSION_COOKIE_HTTPONLY = True      # JavaScript cannot read the login cookie
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# Production behind HTTPS: set DJANGO_HTTPS=True. Cookies are then only sent over
# HTTPS, plain-HTTP requests are redirected, and browsers are told to remember
# HTTPS (HSTS). Leave it off for local development on http://localhost.
if env("DJANGO_HTTPS", "True" if IS_VERCEL else "False").lower() == "true":
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = not IS_VERCEL
    SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", "3600"))   # raise to 31536000 once HTTPS is stable
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # Most hosts terminate HTTPS at a proxy and pass this header on.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.accounts",
    "apps.datasets",
    "apps.analytics",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves static files and the built React app in production (no separate web server needed).
    "whitenoise.middleware.WhiteNoiseMiddleware",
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
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# ── Database: PostgreSQL (URL or DB_*), with /tmp SQLite fallback during Vercel build ──
def _database_from_url(url):
    parsed = urllib.parse.urlparse(url)
    query = dict(urllib.parse.parse_qsl(parsed.query))
    config = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": parsed.path.lstrip("/"),
        "USER": urllib.parse.unquote(parsed.username or ""),
        "PASSWORD": urllib.parse.unquote(parsed.password or ""),
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or "5432"),
    }
    if "sslmode" in query:
        config["OPTIONS"] = {"sslmode": query["sslmode"]}
    return config


_db_url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
if _db_url:
    DATABASES = {"default": _database_from_url(_db_url)}
elif os.environ.get("DB_NAME") or not IS_VERCEL:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("DB_NAME"),
            "USER": env("DB_USER"),
            "PASSWORD": env("DB_PASSWORD"),
            "HOST": env("DB_HOST", "localhost"),
            "PORT": env("DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": "/tmp/iodss.sqlite3",
        }
    }


# ── Passwords: Django stores only salted hashes, never plain text ─────────
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# ── Uploads: privacy model (approved decision D1) ─────────────────────────
# Uploaded CSVs are kept in memory only and never written to a temp file on
# disk. Files larger than the limit below are not accepted.
FILE_UPLOAD_HANDLERS = ["django.core.files.uploadhandler.MemoryFileUploadHandler"]
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # 10 MB


# ── Django REST Framework ─────────────────────────────────────────────────
REST_FRAMEWORK = {
    # Logged-in users are identified by Django's secure session cookie.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    # Every endpoint requires login unless it explicitly says otherwise.
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    # Every error is returned as {"error": {"type", "message", "details"}}.
    "EXCEPTION_HANDLER": "config.exceptions.api_exception_handler",
    # Rate limits per IP address, to slow down password guessing and spam sign-ups.
    # Counters live in Django's cache (in memory for one development server).
    "DEFAULT_THROTTLE_RATES": {
        "login": "10/min",
        "register": "5/hour",
    },
    # The clickable "browsable API" page is only useful while developing.
    "DEFAULT_RENDERER_CLASSES": (
        ["rest_framework.renderers.JSONRenderer", "rest_framework.renderers.BrowsableAPIRenderer"]
        if DEBUG
        else ["rest_framework.renderers.JSONRenderer"]
    ),
}


LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kuala_Lumpur"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"     # filled by `collectstatic` (Django admin CSS/JS)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# The built React app (`frontend/dist` in Docker/local builds, or `backend/frontend_dist`
# when deployed from the backend root on Vercel). WhiteNoise serves /assets and /samples,
# while `config.views.react_app` serves `index.html` for "/" and client-side routes.
_default_dist = BASE_DIR.parent / "frontend" / "dist"
if not _default_dist.is_dir():
    _default_dist = BASE_DIR / "frontend_dist"
FRONTEND_DIST = Path(env("FRONTEND_DIST", str(_default_dist)))
if FRONTEND_DIST.is_dir():
    WHITENOISE_ROOT = FRONTEND_DIST

# Errors go to the console, which is where hosting platforms (e.g. Render) collect logs.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}
