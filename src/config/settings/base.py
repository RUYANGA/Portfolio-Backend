"""
Settings shared by every environment. Values come from environment variables (or backend/.env).

Pick an environment with DJANGO_SETTINGS_MODULE:
  config.settings.development   manage.py default
  config.settings.production    Docker / gunicorn default
  config.settings.test          used automatically by `manage.py test`
"""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

# backend/src/config/settings/base.py → parents[2] is backend/src, parents[3] is backend/
SRC_DIR = Path(__file__).resolve().parents[2]
BASE_DIR = SRC_DIR.parent
load_dotenv(BASE_DIR / ".env")


def env(name, default=""):
    return os.getenv(name, default)


def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


# ---------- Core ----------
SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-change-me")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third party
    "corsheaders",
    "rest_framework",
    "rest_framework.authtoken",
    # Local
    "apps.portfolio",
    "apps.booking",
    "apps.analytics",
    "apps.assistant",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.portfolio.interfaces.middleware.AdminIdempotencyMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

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

# ---------- Database ----------
# PostgreSQL via DATABASE_URL; falls back to SQLite when it's empty.
DATABASES = {
    "default": dj_database_url.parse(
        env("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
    )
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------- Cache (Redis) ----------
# One cache shared by every gunicorn worker: API rate limits, booking calendar feeds and cached
# API responses (apps/caching.py). Set REDIS_URL (e.g. redis://redis:6379/0, or rediss://… for TLS).
# Without it each worker process keeps its own in-memory cache, which is fine for local
# development but means rate limits are counted per worker and responses aren't cached.
REDIS_URL = env("REDIS_URL")
CACHE_KEY_PREFIX = env("CACHE_KEY_PREFIX", "portfolio")
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_URL,
            "KEY_PREFIX": CACHE_KEY_PREFIX,
            "TIMEOUT": 300,
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
                # Fail fast, and keep serving from the database if Redis is down: a cache outage
                # should slow the site down, not take it offline. Errors are still logged.
                "SOCKET_CONNECT_TIMEOUT": 2,
                "SOCKET_TIMEOUT": 2,
                "IGNORE_EXCEPTIONS": True,
                "CONNECTION_POOL_KWARGS": {"max_connections": 50, "health_check_interval": 30},
            },
        }
    }
    DJANGO_REDIS_LOG_IGNORED_EXCEPTIONS = True
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "portfolio",
            "KEY_PREFIX": CACHE_KEY_PREFIX,
        }
    }
# Seconds a cached API response lives. Edits invalidate it immediately (apps/caching.py), so this
# is only a safety net. Off (0) without Redis: per-worker memory caches can't be invalidated together.
API_CACHE_TTL = int(env("API_CACHE_TTL", "3600" if REDIS_URL else "0"))
# Free booking slots also depend on the clock (minimum notice) and the busy calendars, so they're
# cached briefly; new bookings and settings changes still invalidate them at once.
BOOKING_SLOTS_CACHE_TTL = int(env("BOOKING_SLOTS_CACHE_TTL", "30" if REDIS_URL else "0"))

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------- Internationalisation ----------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Kigali"
USE_I18N = True
USE_TZ = True

# ---------- Static and uploaded files ----------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
# Public address of this API, e.g. https://api.example.com. Used for image and file links,
# so they work in browsers even when the site's server reaches the API by an internal name.
PUBLIC_URL = env("PUBLIC_URL").rstrip("/")
# Serve uploaded files from Django (fine for a portfolio's traffic).
# Set to false if a reverse proxy or CDN serves /media/ instead.
SERVE_MEDIA = env_bool("SERVE_MEDIA", True)
# Largest CV PDF the dashboard accepts, in bytes. Default 4 MB: the dashboard's proxy on Vercel
# can't carry much more than 4.5 MB in one request.
CV_UPLOAD_MAX_BYTES = int(env("CV_UPLOAD_MAX_BYTES", str(4 * 1024 * 1024)))
# Starting content loaded by `manage.py seed_portfolio`.
SEED_DIR = BASE_DIR / "seed"

# ---------- API ----------
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
# Optional regex patterns, e.g. ^https://merci-portfolio-[a-z0-9-]+\.vercel\.app$ for Vercel previews.
CORS_ALLOWED_ORIGIN_REGEXES = env_list("CORS_ALLOWED_ORIGIN_REGEXES")

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_THROTTLE_RATES": {"contact": "5/hour", "admin_login": "20/hour", "booking": "5/hour"},
}

# The admin dashboard lives in the Next.js app and talks to /api/admin/.
ADMIN_TOKEN_TTL = int(env("ADMIN_TOKEN_TTL", str(7 * 24 * 3600)))  # seconds a sign-in stays valid
# Django's built-in admin is off by default; set DJANGO_ADMIN_ENABLED=true for emergency access.
DJANGO_ADMIN_ENABLED = env_bool("DJANGO_ADMIN_ENABLED", False)

# ---------- Email (contact-form notifications, optional) ----------
# Leave EMAIL_HOST empty to only store messages (and print them to the console).
EMAIL_HOST = env("EMAIL_HOST")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL") or EMAIL_HOST_USER or "noreply@localhost"
CONTACT_NOTIFY_EMAIL = env("CONTACT_NOTIFY_EMAIL")
# Public address of the Next.js site, e.g. https://merci.dev. The notification email links to
# the dashboard inbox there. Defaults to the first CORS origin, which is usually the site.
# Shared secret between the Next.js site and this API for visitor analytics (any long random string,
# set to the same value on both). Without it, analytics only works with DEBUG on.
ANALYTICS_KEY = env("ANALYTICS_KEY")
SITE_URL = (env("SITE_URL") or next(iter(CORS_ALLOWED_ORIGINS), "")).rstrip("/")
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST else "django.core.mail.backends.console.EmailBackend"
)

# ---------- Meeting booking ----------
# Private iCal addresses of the calendars whose busy time blocks bookings, comma-separated
# (e.g. Google Calendar's "secret address in iCal format" and an Outlook published-calendar ICS
# link). They are secrets: anyone with the link can read the calendar, so keep them in .env only.
# Quotes and spaces pasted along with the links (common in hosting dashboards) are ignored.
BOOKING_BUSY_CALENDARS = [
    url.strip().strip("\"'").strip().replace("webcal://", "https://", 1)
    for url in env_list("BOOKING_BUSY_CALENDARS")
    if url.strip().strip("\"'").strip()
]
# How often each calendar is read again: changes appear on the booking page within this many seconds.
BOOKING_CALENDAR_REFRESH_SECONDS = int(env("BOOKING_CALENDAR_REFRESH_SECONDS", "60"))

# --- Video meeting providers (optional) ---------------------------------------
# Google Meet: create a Google Cloud OAuth client (Desktop) with Calendar API enabled, then obtain
# a refresh token for the calendar owner. Set the calendar ID (usually the owner's email).
GOOGLE_CALENDAR_CLIENT_ID = env("GOOGLE_CALENDAR_CLIENT_ID", "")
GOOGLE_CALENDAR_CLIENT_SECRET = env("GOOGLE_CALENDAR_CLIENT_SECRET", "")
GOOGLE_CALENDAR_REFRESH_TOKEN = env("GOOGLE_CALENDAR_REFRESH_TOKEN", "")
GOOGLE_CALENDAR_ID = env("GOOGLE_CALENDAR_ID", "primary")

# Microsoft Teams: Azure app registration with OnlineMeetings.ReadWrite.All application permission
# and admin consent. MICROSOFT_USER_ID is the organizer's user id or UPN.
MICROSOFT_TENANT_ID = env("MICROSOFT_TENANT_ID", "")
MICROSOFT_CLIENT_ID = env("MICROSOFT_CLIENT_ID", "")
MICROSOFT_CLIENT_SECRET = env("MICROSOFT_CLIENT_SECRET", "")
MICROSOFT_USER_ID = env("MICROSOFT_USER_ID", "")

# ---------- AI assistant ("Ask Merci's AI", POST /api/assistant/chat/) ----------
# Any OpenAI-compatible chat API; Groq by default, with key rotation and fallback models (see
# apps/assistant/clients/failover.py). Server-side only: keys never reach the browser. Without a
# key the chat answers 503 and the site shows a friendly "offline" message.
LLM_API_KEY = env("LLM_API_KEY") or env("GROQ_API_KEY")
LLM_BASE_URL = env("LLM_BASE_URL", "https://api.groq.com/openai/v1")
LLM_MODEL = env("LLM_MODEL", "openai/gpt-oss-120b")
# More keys for the same model, comma-separated (for example from other Groq accounts). Requests
# rotate across every key; a key that is rate limited or failing rests for LLM_COOLDOWN seconds.
LLM_API_KEYS = list(dict.fromkeys(k.strip() for k in [LLM_API_KEY, *env("LLM_API_KEYS", "").split(",")] if k.strip()))


def _fallbacks() -> list[dict]:
    """
    LLM_FALLBACK_1_MODEL … LLM_FALLBACK_5_MODEL, tried in order once every primary key has failed.
    Each may set its own _BASE_URL and _API_KEYS (comma-separated). Left empty, the base URL is the
    primary one, and so are the keys, but only on that same provider (on Groq a different model
    has its own rate limits, even with the same key); a fallback elsewhere needs its own keys.
    """
    found = []
    for n in range(1, 6):
        model = env(f"LLM_FALLBACK_{n}_MODEL", "").strip()
        if not model:
            continue
        keys = [k.strip() for k in env(f"LLM_FALLBACK_{n}_API_KEYS", "").split(",") if k.strip()]
        base_url = env(f"LLM_FALLBACK_{n}_BASE_URL", "").strip() or LLM_BASE_URL
        if not keys and base_url.rstrip("/") == LLM_BASE_URL.rstrip("/"):
            keys = LLM_API_KEYS  # same provider: its keys work for this model too
        # Never send the primary provider's keys to another one: without keys it is left out.
        found.append({"model": model, "base_url": base_url, "api_keys": keys})
    return found


LLM_FALLBACKS = _fallbacks()
# Seconds a rate-limited or failing key rests (shared by every worker through the cache) and how
# long a rejected key (401/403) or a missing model (404) is left out.
LLM_COOLDOWN = int(env("LLM_COOLDOWN", "60"))
LLM_BAD_KEY_COOLDOWN = int(env("LLM_BAD_KEY_COOLDOWN", "900"))
# When every key is rate limited but one is free again within this many seconds (a tokens-per-minute
# limit usually is), wait for it and try once more rather than show the visitor an error.
LLM_MAX_WAIT = float(env("LLM_MAX_WAIT", "30"))
# Low temperature keeps answers close to the portfolio content.
LLM_TEMPERATURE = float(env("LLM_TEMPERATURE", "0.2"))
# For reasoning models (gpt-oss): low | medium | high. Empty to leave it to the provider.
LLM_REASONING_EFFORT = env("LLM_REASONING_EFFORT", "low")
# Most tokens one answer may use (thinking included). Answers are 2-5 sentences, so this is a cap.
ASSISTANT_MAX_TOKENS = int(env("ASSISTANT_MAX_TOKENS", "2048"))
ASSISTANT_TIMEOUT = float(env("ASSISTANT_TIMEOUT", "60"))
# Questions per visitor IP, in DRF's format: 20/hour, 100/day…
ASSISTANT_RATE_LIMIT = env("ASSISTANT_RATE_LIMIT", "20/hour")
# Longest question accepted, and how many recent messages (questions and answers) are sent along.
ASSISTANT_MAX_MESSAGE_CHARS = int(env("ASSISTANT_MAX_MESSAGE_CHARS", "500"))
ASSISTANT_MAX_HISTORY = int(env("ASSISTANT_MAX_HISTORY", "10"))
# Seconds the portfolio content given to the model is cached; any content edit clears it at once.
# Off (0) without Redis, like API_CACHE_TTL.
ASSISTANT_CONTEXT_TTL = int(env("ASSISTANT_CONTEXT_TTL", "600" if REDIS_URL else "0"))
# Keep each question and answer (never the IP) in the ChatLog table.
ASSISTANT_LOG_CHATS = env_bool("ASSISTANT_LOG_CHATS", True)
# The LangGraph agent: most model calls per answer (each tool round adds one).
ASSISTANT_MAX_ITERATIONS = int(env("ASSISTANT_MAX_ITERATIONS") or env("AGENT_MAX_ITERATIONS", "6"))
# In-memory conversation memory per server process: chats idle longer than this many seconds are
# forgotten, and at most this many are kept.
ASSISTANT_MEMORY_TTL = int(env("ASSISTANT_MEMORY_TTL", "3600"))
ASSISTANT_MEMORY_MAX_THREADS = int(env("ASSISTANT_MEMORY_MAX_THREADS", "500"))

# ---------- Logging (to stdout, so Docker collects it) ----------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {"django.server": {"level": "WARNING"}},
}
