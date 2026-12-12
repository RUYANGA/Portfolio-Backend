"""Redis cache backend: health reporting, shared cache behaviour, and surviving an outage."""

import os
import unittest

from django.core.cache import cache, caches
from django.test import TestCase, override_settings

REDIS_URL = os.getenv("TEST_REDIS_URL", "")


class LocalCacheTests(TestCase):
    def test_health_reports_local_cache_without_redis(self):
        self.assertEqual(self.client.get("/api/health/").json()["cache"], "local")


@unittest.skipUnless(REDIS_URL, "set TEST_REDIS_URL (e.g. redis://localhost:6379/15) to test against Redis")
class RedisBackendTests(TestCase):
    """The production backend against a real Redis. CI runs this."""

    def setUp(self):
        self.redis = override_settings(
            REDIS_URL=REDIS_URL,
            CACHES={
                "default": {
                    "BACKEND": "django_redis.cache.RedisCache",
                    "LOCATION": REDIS_URL,
                    "KEY_PREFIX": "portfolio-test",
                    "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
                }
            },
        )
        self.redis.enable()
        caches["default"].clear()

    def tearDown(self):
        caches["default"].clear()
        self.redis.disable()

    def test_values_round_trip_through_redis(self):
        cache.set("greeting", {"hello": "world"}, 30)
        self.assertEqual(cache.get("greeting"), {"hello": "world"})
        self.assertTrue(cache.add("counter", 1))
        self.assertEqual(cache.incr("counter"), 2)

    def test_health_reports_redis(self):
        self.assertEqual(self.client.get("/api/health/").json()["cache"], "ok")

    def test_site_stays_up_when_redis_is_down(self):
        down = {
            "default": {
                "BACKEND": "django_redis.cache.RedisCache",
                "LOCATION": "redis://127.0.0.1:1/0",
                "OPTIONS": {"IGNORE_EXCEPTIONS": True, "SOCKET_CONNECT_TIMEOUT": 0.2},
            }
        }
        with self.settings(REDIS_URL="redis://127.0.0.1:1/0", CACHES=down):
            res = self.client.get("/api/health/")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["cache"], "unavailable")
            # Requests keep being served from the database.
            self.assertEqual(self.client.get("/api/portfolio/").status_code, 200)
