"""Real-time chat logs: each saved exchange is announced to open dashboards."""

from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.assistant.clients import llm
from apps.assistant.models import ChatLog
from apps.assistant.services import live

from .helpers import ask, fake_model, read_events


@override_settings(LLM_API_KEYS=["test-key"], LLM_MODEL="test-model")
class AnnounceTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_a_saved_exchange_is_announced_with_its_conversation_and_place(self):
        visitor = {"country_code": "FR", "country": "France", "city": "Paris"}
        with (
            mock.patch.object(llm, "stream_reply", fake_model("Hello!")),
            mock.patch.object(live.connection, "vendor", "postgresql"),
            mock.patch.object(live.live, "publish") as publish,
        ):
            read_events(ask(self.client, "Hi", session_id="tab-9", visitor=visitor))
        saved = ChatLog.objects.get()
        event = publish.call_args.args[0]
        self.assertEqual(event["type"], "chat")
        self.assertEqual((event["id"], event["key"], event["outcome"]), (saved.pk, "tab-9", saved.outcome))
        self.assertEqual((event["country_code"], event["country"], event["city"]), ("FR", "France", "Paris"))
        self.assertNotIn("question", event)  # the content stays behind the admin API

    def test_a_log_without_a_session_uses_its_own_key(self):
        log = ChatLog.objects.create(question="Q", answer="A")
        with (
            mock.patch.object(live.connection, "vendor", "postgresql"),
            mock.patch.object(live.live, "publish") as publish,
        ):
            live.announce(log)
        self.assertEqual(publish.call_args.args[0]["key"], f"log.{log.pk}")

    def test_nothing_is_announced_without_postgresql(self):
        log = ChatLog.objects.create(question="Q", answer="A")
        with (
            mock.patch.object(live.connection, "vendor", "sqlite"),
            mock.patch.object(live.live, "publish") as publish,
        ):
            live.announce(log)
        publish.assert_not_called()

    def test_a_failed_announcement_never_breaks_the_answer(self):
        with (
            mock.patch.object(llm, "stream_reply", fake_model("Still here")),
            mock.patch("apps.assistant.services.chat.announce", side_effect=RuntimeError("socket down")),
        ):
            events = read_events(ask(self.client, "Hi"))
        self.assertIn("Still here", "".join(e.get("text", "") for e in events))
        self.assertEqual(events[-1], {"type": "done"})
        self.assertEqual(ChatLog.objects.count(), 1)  # saved before the announcement failed
