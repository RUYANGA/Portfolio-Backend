"""Per-IP rate limit on questions."""

from unittest import mock

from django.test import override_settings

from apps.assistant.clients import llm
from apps.portfolio.tests.base import SeedTestCase, seed

from .helpers import ask, fake_model, read_events


@override_settings(LLM_API_KEYS=["test-key"], LLM_MODEL="test-model")
class ThrottleTests(SeedTestCase):
    def setUp(self):
        super().setUp()
        seed()

    @override_settings(ASSISTANT_RATE_LIMIT="2/hour")
    def test_questions_are_rate_limited_per_ip(self):
        with mock.patch.object(llm, "stream_reply", fake_model("ok")):
            for _ in range(2):
                read_events(ask(self.client, "Hi"))
            res = ask(self.client, "Hi again")
        self.assertEqual(res.status_code, 429)
        self.assertIn("question limit", res.json()["detail"])
        self.assertIn("Retry-After", res)
        # Another visitor is unaffected.
        with mock.patch.object(llm, "stream_reply", fake_model("ok")):
            other = ask(self.client, "Hi", REMOTE_ADDR="203.0.113.9")
            self.assertEqual(other.status_code, 200)
            read_events(other)
