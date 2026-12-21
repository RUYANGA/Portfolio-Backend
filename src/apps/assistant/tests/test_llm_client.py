"""The model client: request settings, stream parsing and error mapping, with the API faked."""

from types import SimpleNamespace
from unittest import mock

import httpx2
import openai
from asgiref.sync import async_to_sync
from django.test import SimpleTestCase, override_settings

from apps.assistant.clients import llm
from apps.assistant.exceptions import AssistantUnavailable

REQUEST = httpx2.Request("POST", "https://api.example.test/v1/chat/completions")


def chunk(text=None, finish_reason=None, usage=None, model="openai/gpt-oss-120b"):
    choices = (
        []
        if text is None and finish_reason is None
        else [SimpleNamespace(delta=SimpleNamespace(content=text), finish_reason=finish_reason)]
    )
    return SimpleNamespace(model=model, choices=choices, usage=usage)


class FakeStream:
    def __init__(self, chunks):
        self.chunks = chunks

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for c in self.chunks:
            yield c


def fake_client(result):
    """A stand-in AsyncOpenAI whose chat.completions.create returns `result` (or raises it)."""
    client = mock.MagicMock()

    async def create(**kwargs):
        client.sent = kwargs
        if isinstance(result, Exception):
            raise result
        return FakeStream(result)

    async def close():
        client.closed = True

    client.chat.completions.create = create
    client.close = close
    return client


def run(client):
    """Collect the streamed text and the filled-in ReplyInfo."""
    info = llm.ReplyInfo()

    async def collect():
        with mock.patch.object(openai, "AsyncOpenAI", return_value=client) as factory:
            parts = [t async for t in llm.stream_reply("RULES", "CONTEXT", [{"role": "user", "content": "Q"}], info)]
        return parts, factory

    parts, factory = async_to_sync(collect)()
    return "".join(parts), info, factory


@override_settings(
    LLM_API_KEY="key",
    LLM_BASE_URL="https://api.example.test/v1",
    LLM_MODEL="openai/gpt-oss-120b",
    LLM_TEMPERATURE=0.2,
    LLM_REASONING_EFFORT="low",
    ASSISTANT_MAX_TOKENS=512,
)
class StreamReplyTests(SimpleTestCase):
    def test_streams_text_and_reports_usage(self):
        usage = SimpleNamespace(prompt_tokens=900, completion_tokens=30)
        client = fake_client([chunk("He used "), chunk("Kafka."), chunk(finish_reason="stop"), chunk(usage=usage)])

        text, info, factory = run(client)

        self.assertEqual(text, "He used Kafka.")
        self.assertEqual(
            (info.model, info.finish_reason, info.input_tokens, info.output_tokens),
            ("openai/gpt-oss-120b", "stop", 900, 30),
        )
        self.assertEqual(factory.call_args.kwargs["api_key"], "key")
        self.assertEqual(factory.call_args.kwargs["base_url"], "https://api.example.test/v1")
        self.assertTrue(client.closed)

    def test_request_carries_the_prompt_context_and_limits(self):
        client = fake_client([chunk("ok", finish_reason="stop")])
        run(client)
        sent = client.sent
        self.assertEqual(sent["messages"][0]["role"], "system")
        self.assertIn("RULES", sent["messages"][0]["content"])
        self.assertIn("CONTEXT", sent["messages"][0]["content"])
        self.assertEqual(sent["messages"][1:], [{"role": "user", "content": "Q"}])
        self.assertEqual((sent["model"], sent["temperature"]), ("openai/gpt-oss-120b", 0.2))
        self.assertEqual((sent["max_completion_tokens"], sent["reasoning_effort"]), (512, "low"))
        self.assertTrue(sent["stream"])

    @override_settings(LLM_REASONING_EFFORT="")
    def test_reasoning_effort_is_left_out_when_empty(self):
        client = fake_client([chunk("ok")])
        run(client)
        self.assertNotIn("reasoning_effort", client.sent)

    def test_provider_errors_become_assistant_unavailable(self):
        response = httpx2.Response(429, request=REQUEST)
        errors = [
            openai.RateLimitError("slow down", response=response, body=None),
            openai.APIStatusError("bad", response=httpx2.Response(500, request=REQUEST), body=None),
            openai.APIConnectionError(request=REQUEST),
        ]
        for error in errors:
            with self.subTest(error=type(error).__name__):
                client = fake_client(error)
                with self.assertRaises(AssistantUnavailable):
                    run(client)
                self.assertTrue(client.closed)

    @override_settings(LLM_API_KEY="")
    def test_not_configured_without_a_key(self):
        self.assertFalse(llm.is_configured())
