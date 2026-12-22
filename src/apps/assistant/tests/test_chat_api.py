"""POST /api/assistant/chat/ with the model mocked: streaming, validation, errors and logging."""

from unittest import mock

from django.test import override_settings

from apps.assistant.clients import llm
from apps.assistant.models import ChatLog
from apps.portfolio.models import Profile
from apps.portfolio.tests.base import SeedTestCase, seed

from .helpers import URL, ask, fake_model, read_events


@override_settings(LLM_API_KEYS=["test-key"], LLM_MODEL="test-model", ASSISTANT_RATE_LIMIT="100/hour")
class ChatEndpointTests(SeedTestCase):
    def setUp(self):
        super().setUp()
        seed()

    def test_answer_streams_and_is_logged_without_the_ip(self):
        calls: list = []
        with mock.patch.object(llm, "stream_reply", fake_model("He has ", "used Kafka.", calls=calls)):
            res = ask(self.client, "Has Merci worked with Kafka?")
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res["Content-Type"].startswith("text/event-stream"))
            events = read_events(res)

        self.assertEqual("".join(e["text"] for e in events if e["type"] == "delta"), "He has used Kafka.")
        self.assertEqual(events[-1], {"type": "done"})
        sent = calls[0]
        self.assertIn(Profile.objects.get().name, sent["system"])
        self.assertIn("## Work experience", sent["context"])
        self.assertEqual(sent["messages"], [{"role": "user", "content": "Has Merci worked with Kafka?"}])

        log = ChatLog.objects.get()
        self.assertEqual(
            (log.question, log.answer, log.outcome), ("Has Merci worked with Kafka?", "He has used Kafka.", "answered")
        )
        self.assertEqual((log.session_id, log.model, log.output_tokens), ("tab-1", "test-model", 40))
        self.assertNotIn("ip", {f.name for f in ChatLog._meta.fields})

    @override_settings(ASSISTANT_MAX_HISTORY=4)
    def test_only_recent_history_is_sent_and_it_starts_with_a_question(self):
        history = []
        for n in range(4):
            history += [{"role": "user", "content": f"q{n}"}, {"role": "assistant", "content": f"a{n}"}]
        calls: list = []
        with mock.patch.object(llm, "stream_reply", fake_model("ok", calls=calls)):
            read_events(ask(self.client, "q4", history))
        # The last 4 messages are a2, q3, a3, q4: trimmed to start at a question.
        self.assertEqual([m["content"] for m in calls[0]["messages"]], ["q3", "a3", "q4"])

    def test_any_accept_header_is_served(self):
        # Regression: the widget sends Accept: text/event-stream, which DRF used to reject with 406.
        for accept in ("text/event-stream", "application/json", "*/*", "text/html"):
            with self.subTest(accept=accept), mock.patch.object(llm, "stream_reply", fake_model("ok")):
                res = ask(self.client, "Hi", HTTP_ACCEPT=accept)
                self.assertEqual(res.status_code, 200)
                self.assertEqual(read_events(res)[-1], {"type": "done"})

    def test_errors_are_json_even_when_a_stream_was_requested(self):
        res = ask(self.client, "x" * 501, HTTP_ACCEPT="text/event-stream")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res["Content-Type"], "application/json")
        self.assertIn("500 characters", res.json()["detail"])

    def test_long_questions_are_rejected_with_a_friendly_message(self):
        res = ask(self.client, "x" * 501)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["detail"], "Please keep questions under 500 characters.")

    def test_conversation_must_end_with_a_question(self):
        res = self.client.post(
            URL, {"messages": [{"role": "assistant", "content": "Hi"}]}, content_type="application/json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("question", res.json()["detail"])

    def test_model_errors_end_the_stream_with_a_friendly_error(self):
        with mock.patch.object(llm, "stream_reply", fake_model(fail=True)):
            events = read_events(ask(self.client, "What's his salary?"))
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("try again", events[-1]["message"])
        self.assertEqual(ChatLog.objects.get().outcome, "error")

    def test_declined_and_cut_off_answers_are_explained(self):
        with mock.patch.object(llm, "stream_reply", fake_model(finish_reason="content_filter")):
            events = read_events(ask(self.client, "Something off-limits"))
        self.assertIn("I can only answer questions about Merci", events[0]["text"])
        with mock.patch.object(llm, "stream_reply", fake_model("Long answer", finish_reason="length")):
            events = read_events(ask(self.client, "Tell me everything"))
        self.assertIn("follow-up", events[-2]["text"])
        self.assertEqual(list(ChatLog.objects.values_list("outcome", flat=True)), ["truncated", "declined"])

    @override_settings(LLM_API_KEYS=[])
    def test_without_an_api_key_the_assistant_is_offline(self):
        res = ask(self.client, "Hello?")
        self.assertEqual(res.status_code, 503)
        self.assertIn("offline", res.json()["detail"])
