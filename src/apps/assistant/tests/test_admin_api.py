"""Dashboard chat-log endpoints: summary, conversation list (search, filters, pages), detail, delete."""

from datetime import timedelta
from typing import Any

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.assistant.interfaces.api import admin_views
from apps.assistant.models import ChatLog

URL = "/api/admin/assistant/"


def log(session: str, question: str, outcome: str = "answered", days_ago: float = 0, **extra) -> ChatLog:
    entry = ChatLog.objects.create(
        session_id=session, question=question, answer=f"About {question}", outcome=outcome, **extra
    )
    ChatLog.objects.filter(pk=entry.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
    entry.refresh_from_db()
    return entry


class ChatLogAdminApiTests(TestCase):
    def setUp(self):
        cache.clear()
        get_user_model().objects.create_superuser("owner", "o@example.com", "owner-pass-123")
        res = self.client.post(
            "/api/admin/auth/login/",
            {"username": "owner", "password": "owner-pass-123"},
            content_type="application/json",
        )
        self.auth: dict[str, Any] = {"HTTP_AUTHORIZATION": f"Token {res.json()['token']}"}
        london = {"country_code": "GB", "country": "United Kingdom", "city": "London"}
        log("tab-a", "What does he do?", days_ago=0.2, input_tokens=1000, output_tokens=50, duration_ms=900, **london)
        log("tab-a", "Is he available?", days_ago=0.1, input_tokens=1100, output_tokens=40, duration_ms=1100, **london)
        log("tab-b", "Write my essay", outcome="declined", days_ago=1, country_code="RW", country="Rwanda")
        self.single = log("", "Kafka experience?", outcome="error", days_ago=2)
        log("tab-old", "Old question", days_ago=60)

    def get(self, path: str, **params):
        return self.client.get(URL + path, params, **self.auth)

    def test_requires_a_staff_token(self):
        for path in ("summary/", "conversations/", "conversations/tab-a/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(URL + path).status_code, 401)

    def test_summary_counts_the_period(self):
        data = self.get("summary/", days=30).json()
        self.assertEqual(
            {k: data[k] for k in ("questions", "conversations", "answered", "declined", "errors", "truncated")},
            {"questions": 4, "conversations": 3, "answered": 2, "declined": 1, "errors": 1, "truncated": 0},
        )
        self.assertEqual((data["input_tokens"], data["output_tokens"], data["avg_duration_ms"]), (2100, 90, 1000))
        self.assertEqual(sum(d["questions"] for d in data["per_day"]), 4)
        self.assertEqual(len(data["per_day"]), 30)  # every day, quiet ones as 0
        self.assertEqual(self.get("summary/", days=365).json()["questions"], 5)

    def test_conversations_newest_first_with_a_summary_each(self):
        data = self.get("conversations/").json()
        self.assertEqual(data["count"], 3)
        first = data["results"][0]
        self.assertEqual([c["key"] for c in data["results"]], ["tab-a", "tab-b", f"log.{self.single.pk}"])
        self.assertEqual(
            (first["questions"], first["first_question"], first["last_question"]),
            (2, "What does he do?", "Is he available?"),
        )
        self.assertEqual([c["outcome"] for c in data["results"]], ["answered", "declined", "error"])

    def test_search_and_outcome_filters(self):
        keys = lambda **p: [c["key"] for c in self.get("conversations/", **p).json()["results"]]  # noqa: E731
        self.assertEqual(keys(q="available"), ["tab-a"])
        self.assertEqual(keys(q="about kafka"), [f"log.{self.single.pk}"])  # answers are searched too
        self.assertEqual(keys(outcome="issues"), ["tab-b", f"log.{self.single.pk}"])
        self.assertEqual(keys(outcome="declined"), ["tab-b"])
        self.assertEqual(keys(days=365, q="old"), ["tab-old"])

    def test_pages(self):
        admin_views.PAGE_SIZE, size = 2, admin_views.PAGE_SIZE
        try:
            second = self.get("conversations/", page=2).json()
        finally:
            admin_views.PAGE_SIZE = size
        self.assertEqual((second["count"], [c["key"] for c in second["results"]]), (3, [f"log.{self.single.pk}"]))

    def test_detail_lists_every_exchange_in_order(self):
        data = self.get("conversations/tab-a/").json()
        self.assertEqual([e["question"] for e in data["exchanges"]], ["What does he do?", "Is he available?"])
        self.assertEqual(data["exchanges"][0]["answer"], "About What does he do?")
        self.assertEqual(self.get(f"conversations/log.{self.single.pk}/").json()["questions"], 1)
        self.assertEqual(self.get("conversations/missing/").status_code, 404)
        self.assertEqual(self.get("conversations/log.abc/").status_code, 404)

    def test_delete_a_conversation(self):
        res = self.client.delete(URL + "conversations/tab-a/", **self.auth)
        self.assertEqual(res.status_code, 204)
        self.assertFalse(ChatLog.objects.filter(session_id="tab-a").exists())
        self.assertEqual(ChatLog.objects.count(), 3)
        self.assertEqual(self.client.delete(URL + "conversations/tab-a/", **self.auth).status_code, 404)
        # A single log key never deletes logs that belong to a session.
        self.assertEqual(self.client.delete(URL + f"conversations/log.{self.single.pk}/", **self.auth).status_code, 204)
        self.assertTrue(ChatLog.objects.filter(session_id="tab-b").exists())

    def test_locations_on_conversations_exchanges_and_summary(self):
        first, second, third = self.get("conversations/").json()["results"]
        self.assertEqual((first["country_code"], first["country"], first["city"]), ("GB", "United Kingdom", "London"))
        self.assertEqual((second["country"], second["city"]), ("Rwanda", ""))
        self.assertEqual(third["country_code"], "")  # unknown location
        exchange = self.get("conversations/tab-a/").json()["exchanges"][0]
        self.assertEqual(exchange["city"], "London")
        countries = self.get("summary/").json()["countries"]
        self.assertEqual(
            countries,
            [
                {"country_code": "GB", "country": "United Kingdom", "questions": 2},
                {"country_code": "RW", "country": "Rwanda", "questions": 1},
            ],
        )

    def test_filter_by_country(self):
        keys = [c["key"] for c in self.get("conversations/", country="rw").json()["results"]]
        self.assertEqual(keys, ["tab-b"])

    def test_delete_all_logs(self):
        self.assertEqual(self.client.delete(URL + "conversations/").status_code, 401)  # staff only
        res = self.client.delete(URL + "conversations/", **self.auth)
        self.assertEqual(res.json(), {"deleted": 5})
        self.assertFalse(ChatLog.objects.exists())

    def test_top_countries_include_logs_without_a_code_and_stop_at_five(self):
        log("tab-c", "Hello", country="Kenya")  # older widget: name only
        for code, name in [("FR", "France"), ("DE", "Germany"), ("US", "United States"), ("JP", "Japan")]:
            log(f"tab-{code}", "Hi", country_code=code, country=name)
        countries = self.get("summary/").json()["countries"]
        self.assertEqual(len(countries), 5)
        self.assertEqual(countries[0]["country_code"], "GB")
        names = [c["country"] for c in self.get("summary/").json()["countries"]]
        self.assertNotIn("", names)
        self.assertEqual([c["key"] for c in self.get("conversations/", country="kenya").json()["results"]], ["tab-c"])
