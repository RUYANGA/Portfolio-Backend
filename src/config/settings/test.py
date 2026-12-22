"""Test run: fast password hashing, plain static storage, quiet logs. Used by `manage.py test`."""

from .base import *  # noqa: F401,F403

DEBUG = False
SECRET_KEY = "test-secret-key-not-used-anywhere-else-0123456789"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
# The production static manifest only exists after collectstatic.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
# Tests never touch a real Redis, even if REDIS_URL is set in .env; test_redis.py and
# test_cache.py opt in when TEST_REDIS_URL is set. Response caching stays on so it is exercised,
# and every test starts with an empty cache.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "tests"}}
TEST_RUNNER = "config.test_runner.CacheIsolatedRunner"
API_CACHE_TTL = 300
BOOKING_SLOTS_CACHE_TTL = 30
ASSISTANT_CONTEXT_TTL = 600
LLM_API_KEY = ""  # tests mock the model; never call the real API
LLM_API_KEYS = []
LLM_FALLBACKS = []
LOGGING = {"version": 1, "disable_existing_loggers": False, "root": {"level": "CRITICAL"}}
LLM_MAX_WAIT = 0.0  # tests never sleep unless they ask to
