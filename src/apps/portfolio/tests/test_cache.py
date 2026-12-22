"""API cache (apps/caching.py): what is cached, what invalidates it, HTTP revalidation, Redis."""

import os
import unittest
from datetime import timedelta
from io import StringIO
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.cache import cache, caches
from django.core.management import CommandError, call_command
from django.test import override_settings
from django.utils import timezone

from apps import caching
from apps.analytics.services import report
from apps.booking.models import WEEKDAYS, Booking, BookingSettings, MeetingType
from apps.portfolio.models import ContactSubject, Profile, Project, SkillGroup

from .base import SeedTestCase, seed


class CacheTestCase(SeedTestCase):
    def setUp(self):
        super().setUp()
        seed()

    def get(self, path="/api/portfolio/", **extra):
        res = self.client.get(path, **extra)
        self.assertEqual(res.status_code, 200, res.content)
        return res

    def assertHit(self, path="/api/portfolio/", **extra):
        self.assertEqual(self.get(path, **extra).headers["X-Cache"], "HIT")

    def assertMiss(self, path="/api/portfolio/", **extra):
        self.assertEqual(self.get(path, **extra).headers["X-Cache"], "MISS")

    def login(self):
        get_user_model().objects.create_superuser("owner", "o@example.com", "owner-pass-123")
        token = self.client.post(
            "/api/admin/auth/login/",
            {"username": "owner", "password": "owner-pass-123"},
            content_type="application/json",
        ).json()["token"]
        return {"HTTP_AUTHORIZATION": f"Token {token}"}


class PortfolioCacheTests(CacheTestCase):
    def test_second_request_is_served_from_the_cache(self):
        self.assertMiss()
        with self.assertNumQueries(0):
            self.assertHit()

    def test_profile_and_project_endpoints_are_cached(self):
        slug = Project.objects.order_by("pk")[0].slug
        for path in ("/api/profile/", f"/api/projects/{slug}/"):
            self.assertMiss(path)
            self.assertHit(path)

    def test_unknown_project_is_not_cached(self):
        self.assertEqual(self.client.get("/api/projects/nope/").status_code, 404)
        Project.objects.create(slug="nope", title="Now it exists")
        self.assertEqual(self.client.get("/api/projects/nope/").status_code, 200)

    def test_saving_content_invalidates_the_cache(self):
        self.get()
        profile = Profile.objects.get()
        profile.name = "New Name"
        profile.save()
        res = self.get()
        self.assertEqual(res.headers["X-Cache"], "MISS")
        self.assertEqual(res.json()["profile"]["name"], "New Name")

    def test_deleting_content_invalidates_the_cache(self):
        self.get()
        ContactSubject.objects.filter(is_active=True)[0].delete()
        self.assertMiss()

    def test_contact_messages_do_not_invalidate_the_cache(self):
        self.get()
        self.client.post(
            "/api/contact/",
            {"name": "A", "email": "a@example.com", "message": "Hello there, nice portfolio."},
            content_type="application/json",
        )
        self.assertHit()

    def test_dashboard_reorder_invalidates_the_cache(self):
        auth = self.login()
        self.get()
        ids = list(reversed(SkillGroup.objects.values_list("id", flat=True)))
        self.client.post("/api/admin/skill-groups/reorder/", {"ids": ids}, content_type="application/json", **auth)
        res = self.get()
        self.assertEqual(res.headers["X-Cache"], "MISS")
        self.assertEqual(res.json()["skill_groups"][0]["name"], SkillGroup.objects.get(pk=ids[0]).name)

    @override_settings(PUBLIC_URL="")
    def test_entries_are_kept_per_host_when_urls_come_from_the_request(self):
        self.get(HTTP_HOST="localhost")
        self.assertMiss(HTTP_HOST="127.0.0.1")

    @override_settings(PUBLIC_URL="https://api.example.com")
    def test_entries_are_shared_across_hosts_with_a_public_url(self):
        self.get(HTTP_HOST="localhost")
        self.assertHit(HTTP_HOST="127.0.0.1")

    @override_settings(API_CACHE_TTL=0)
    def test_a_zero_ttl_turns_caching_off(self):
        self.get()
        self.assertMiss()

    def test_a_lost_version_key_does_not_revive_old_entries(self):
        self.get()
        cache.delete(caching._version_key(caching.Tag.PORTFOLIO))
        self.assertMiss()


class HttpRevalidationTests(CacheTestCase):
    def test_etag_lets_clients_revalidate(self):
        first = self.get()
        etag = first.headers["ETag"]
        self.assertEqual(first.headers["Cache-Control"], "no-cache")
        with self.assertNumQueries(0):
            res = self.client.get("/api/portfolio/", HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(res.status_code, 304)
        self.assertEqual(res.content, b"")

    def test_etag_changes_when_content_changes(self):
        etag = self.get().headers["ETag"]
        project = Project.objects.order_by("pk")[0]
        project.title = "Renamed"
        project.save()
        res = self.client.get("/api/portfolio/", HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(res.status_code, 200)
        self.assertNotEqual(res.headers["ETag"], etag)


class LivePanelCacheTests(CacheTestCase):
    def test_random_endpoints_cache_the_pool_and_still_vary(self):
        self.assertMiss("/api/projects/random/")
        with self.assertNumQueries(0):
            titles = {self.get("/api/projects/random/").json()["title"] for _ in range(25)}
        self.assertGreater(len(titles), 1)
        self.assertEqual(self.get("/api/projects/random/").headers["Cache-Control"], "no-store")

    def test_random_pool_is_invalidated(self):
        self.get("/api/projects/random/")
        Project.objects.all().delete()
        self.assertEqual(self.client.get("/api/projects/random/").status_code, 404)

    def test_current_experience_is_cached(self):
        self.assertMiss("/api/experience/current/")
        self.assertHit("/api/experience/current/")

    def test_stats_counts_are_cached_but_the_time_is_live(self):
        first = self.get("/api/stats/").json()
        later = timezone.now() + timedelta(hours=1)
        with (
            self.assertNumQueries(0),
            mock.patch("apps.portfolio.interfaces.api.public.live.timezone.now", return_value=later),
        ):
            second = self.get("/api/stats/")
        self.assertEqual(second.headers["X-Cache"], "HIT")
        self.assertNotEqual(second.json()["served_at"], first["served_at"])

    def test_stats_are_invalidated_by_meeting_types(self):
        before = self.get("/api/stats/").json()["meeting_types"]
        MeetingType.objects.create(slug="new-type", title="New", duration_minutes=15)
        self.assertEqual(self.get("/api/stats/").json()["meeting_types"], before + 1)


@override_settings(BOOKING_BUSY_CALENDARS=[], EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class BookingCacheTests(CacheTestCase):
    def setUp(self):
        super().setUp()
        config = BookingSettings.load()
        config.weekly_hours = {day: [["00:00", "23:59"]] for day in WEEKDAYS}
        config.min_notice_hours = 1
        config.daily_limit = 0
        config.save()
        self.type = MeetingType.objects.filter(is_active=True).first() or MeetingType.objects.create(
            slug="intro-call", title="Intro call", duration_minutes=30
        )
        now = timezone.now().astimezone(ZoneInfo("UTC")).replace(microsecond=0)
        self.slots_url = "/api/booking/slots/"
        self.query = {"type": self.type.slug, "start": now.isoformat(), "end": (now + timedelta(days=2)).isoformat()}

    def slots(self):
        res = self.client.get(self.slots_url, self.query)
        self.assertEqual(res.status_code, 200, res.content)
        return res

    def test_booking_rules_are_cached(self):
        self.assertMiss("/api/booking/")
        self.assertHit("/api/booking/")
        self.type.title = "Renamed"
        self.type.save()
        self.assertMiss("/api/booking/")

    def test_slots_are_cached_until_a_booking_takes_one(self):
        first = self.slots()
        self.assertEqual(first.headers["X-Cache"], "MISS")
        self.assertEqual(self.slots().headers["X-Cache"], "HIT")
        taken = first.json()["slots"][0]
        res = self.client.post(
            "/api/booking/",
            {"type": self.type.slug, "start": taken, "name": "Sam", "email": "s@example.com", "notes": "Hi"},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 201, res.content)
        after = self.slots()
        self.assertEqual(after.headers["X-Cache"], "MISS")
        self.assertNotIn(taken, after.json()["slots"])

    def test_sending_a_reminder_does_not_invalidate_slots(self):
        start = timezone.now() + timedelta(days=1)
        booking = Booking.objects.create(
            meeting_type=self.type, title="t", start=start, end=start + timedelta(minutes=30), name="A", email="a@x.io"
        )
        self.slots()
        booking.reminders_sent = [60]
        booking.save(update_fields=["reminders_sent"])
        self.assertEqual(self.slots().headers["X-Cache"], "HIT")

    def test_unknown_type_is_not_cached(self):
        query = {**self.query, "type": "later"}
        self.assertEqual(self.client.get(self.slots_url, query).status_code, 404)
        MeetingType.objects.create(slug="later", title="Later", duration_minutes=15)
        self.assertEqual(self.client.get(self.slots_url, query).status_code, 200)


class AnalyticsCacheTests(CacheTestCase):
    def test_previous_period_is_computed_once(self):
        tz = ZoneInfo("UTC")
        with mock.patch.object(report, "load_visits", wraps=report.load_visits) as load:
            report.build(30, tz, {})
            report.build(30, tz, {})
        self.assertEqual(load.call_count, 3)  # current period twice, previous period once

    def test_filters_get_their_own_entry(self):
        tz = ZoneInfo("UTC")
        with mock.patch.object(report, "load_visits", wraps=report.load_visits) as load:
            report.build(30, tz, {})
            report.build(30, tz, {"country": "RW"})
        self.assertEqual(load.call_count, 4)


class ClearCacheCommandTests(CacheTestCase):
    def test_invalidates_every_tag_by_default(self):
        self.get()
        call_command("clear_cache", stdout=StringIO())
        self.assertMiss()

    def test_invalidates_only_the_named_tags(self):
        self.get()
        call_command("clear_cache", "booking", stdout=StringIO())
        self.assertHit()

    def test_rejects_unknown_tags(self):
        with self.assertRaises(CommandError):
            call_command("clear_cache", "nope", stdout=StringIO())


REDIS_URL = os.getenv("TEST_REDIS_URL", "")


@unittest.skipUnless(REDIS_URL, "set TEST_REDIS_URL (e.g. redis://localhost:6379/15) to test against Redis")
class RedisBackendTests(CacheTestCase):
    """Invalidation against a real Redis (health and outage behaviour: test_redis.py). CI runs this."""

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
        super().setUp()

    def tearDown(self):
        caches["default"].clear()
        super().tearDown()  # undo overrides in reverse order, or the Redis settings outlive this test
        self.redis.disable()

    def test_responses_are_cached_and_invalidated_in_redis(self):
        self.assertMiss()
        self.assertHit()
        project = Project.objects.order_by("pk")[0]
        project.title = "Renamed"
        project.save()
        res = self.get()
        self.assertEqual(res.headers["X-Cache"], "MISS")
        self.assertIn("Renamed", [p["title"] for p in res.json()["projects"]])
