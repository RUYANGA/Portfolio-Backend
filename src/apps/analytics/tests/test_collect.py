"""Collecting page views and actions from the site's server."""

import json

from django.test import TestCase, override_settings

from apps.analytics.models import Hit
from apps.analytics.services.collect import parse_user_agent

from .helpers import CHROME, IPHONE, KEY


@override_settings(ANALYTICS_KEY=KEY, SITE_URL="https://www.ruyanga.com")
class CollectTests(TestCase):
    def collect(self, key=KEY, **data):
        body = {"type": "view", "path": "/", "ua": CHROME, "ip": "203.0.113.5", "session": "s1", **data}
        return self.client.post(
            "/api/analytics/collect/", json.dumps(body), content_type="application/json", HTTP_X_ANALYTICS_KEY=key
        )

    def test_view_is_stored_without_the_ip(self):
        res = self.collect(country="rw", city="Kigali", referrer="https://www.linkedin.com/feed/", language="en-US")
        self.assertEqual(res.status_code, 201)
        hit = Hit.objects.get(id=res.json()["id"])
        self.assertEqual((hit.country, hit.city, hit.referrer, hit.language), ("RW", "Kigali", "linkedin.com", "en"))
        self.assertEqual((hit.device, hit.browser, hit.os), ("Desktop", "Chrome", "Windows"))
        self.assertEqual(len(hit.visitor), 16)
        self.assertNotIn("203.0.113.5", str(Hit.objects.values().first()))

    def test_key_is_required(self):
        self.assertEqual(self.collect(key="wrong").status_code, 403)
        with override_settings(ANALYTICS_KEY="", DEBUG=False):
            self.assertEqual(self.collect(key="").status_code, 503)
        self.assertFalse(Hit.objects.exists())

    def test_bots_and_own_site_referrers_are_ignored(self):
        self.assertEqual(self.collect(ua="Googlebot/2.1 (+http://www.google.com/bot.html)").status_code, 204)
        self.assertFalse(Hit.objects.exists())
        self.collect(referrer="https://ruyanga.com/projects")
        self.assertEqual(Hit.objects.get().referrer, "")

    def test_private_tokens_are_stripped_from_paths(self):
        self.collect(path="/book/manage/secret-token-123?x=1")
        self.assertEqual(Hit.objects.get().path, "/book/manage")

    def test_scroll_depth_only_grows(self):
        hit_id = self.collect().json()["id"]
        self.collect(type="leave", id=hit_id, seconds=10, scroll=80)
        self.collect(type="leave", id=hit_id, seconds=20, scroll=40)
        hit = Hit.objects.get()
        self.assertEqual((hit.duration, hit.scroll), (20, 80))

    def test_returning_flag_and_event_target(self):
        self.collect(returning=True)
        self.collect(type="event", name="outbound", target="github.com")
        view, event = Hit.objects.order_by("id")
        self.assertTrue(view.returning)
        self.assertEqual((event.name, event.target), ("outbound", "github.com"))

    def test_time_on_page_is_recorded_and_capped(self):
        hit_id = self.collect().json()["id"]
        self.collect(type="leave", id=hit_id, seconds=42)
        self.assertEqual(Hit.objects.get().duration, 42)
        self.collect(type="leave", id=hit_id, seconds=99999)
        self.assertEqual(Hit.objects.get().duration, 1800)
        self.collect(type="leave", id=hit_id, seconds=5, session="someone-else")
        self.assertEqual(Hit.objects.get().duration, 1800)

    def test_events(self):
        self.assertEqual(self.collect(type="event", name="cv_download").status_code, 201)
        self.assertEqual(self.collect(type="event", name="anything").status_code, 400)
        self.assertEqual(Hit.objects.get().kind, Hit.Kind.EVENT)

    def test_user_agent_parsing(self):
        self.assertEqual(parse_user_agent(IPHONE), ("Mobile", "Safari", "iOS"))
