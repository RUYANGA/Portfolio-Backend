"""Key rotation, resting keys and fallback models, with the provider faked."""

import os
from typing import Any
from unittest import mock

import httpx2
import openai
from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_openai import ChatOpenAI

from apps.assistant.agent import memory as memory_module
from apps.assistant.agent.memory import ConversationMemory
from apps.assistant.clients import failover, llm
from apps.assistant.clients.failover import Deployment, FailoverChatModel

REQUEST = httpx2.Request("POST", "https://api.example.test/v1/chat/completions")


def status_error(
    cls: type[openai.APIStatusError], code: int, headers: dict[str, str] | None = None
) -> openai.APIStatusError:
    return cls("failed", response=httpx2.Response(code, request=REQUEST, headers=headers or {}), body=None)


def rate_limited(retry_after: str = "", message: str = "failed") -> openai.APIStatusError:
    headers = {"retry-after": retry_after} if retry_after else {}
    return openai.RateLimitError(message, response=httpx2.Response(429, request=REQUEST, headers=headers), body=None)


class Provider(BaseChatModel):
    """One key at the fake provider: streams `text` word by word, or raises `error` (after
    `fail_after` words, to fail mid-answer)."""

    name_: str = ""
    text: str = "Hello there"
    error: Exception | None = None
    fail_after: int = 0
    calls: Any = None  # shared with the test (Any keeps the same list)
    bound: Any = None

    @property
    def _llm_type(self) -> str:
        return "provider"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "Provider":
        self.bound.append(tools)
        return self

    def _generate(self, messages: list[Any], stop: Any = None, run_manager: Any = None, **kw: Any) -> ChatResult:
        chunks = list(self._stream(messages))
        return ChatResult(generations=[ChatGeneration(message=AIMessage("".join(c.text for c in chunks)))])

    def _words(self) -> list[str]:
        self.calls.append(self.name_)
        return [w + " " for w in self.text.split(" ")]

    def _stream(self, messages: list[Any], stop: Any = None, run_manager: Any = None, **kw: Any):
        for i, word in enumerate(self._words()):
            if self.error and i == self.fail_after:
                raise self.error
            yield ChatGenerationChunk(message=AIMessageChunk(content=word))
        if self.error and self.fail_after >= len(self.text.split(" ")):
            raise self.error

    async def _astream(self, messages: list[Any], stop: Any = None, run_manager: Any = None, **kw: Any):
        for chunk in self._stream(messages):
            if run_manager:  # like ChatOpenAI: report each token to the callbacks
                await run_manager.on_llm_new_token(chunk.text, chunk=chunk)
            yield chunk


@override_settings(
    LLM_MODEL="big",
    LLM_BASE_URL="https://api.example.test/v1",
    LLM_API_KEYS=["k1", "k2"],
    LLM_FALLBACKS=[{"model": "small", "base_url": "https://api.example.test/v1", "api_keys": ["k1"]}],
    LLM_COOLDOWN=60,
    LLM_BAD_KEY_COOLDOWN=900,
)
class FailoverTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.calls: list[str] = []
        self.providers: dict[str, Provider] = {}
        patcher = mock.patch.object(failover, "client", side_effect=self.provider)
        patcher.start()
        self.addCleanup(patcher.stop)
        turn = mock.patch.object(failover, "_turn", iter(range(0, 1000, 2)))  # keeps k1 first
        turn.start()
        self.addCleanup(turn.stop)

    def provider(self, d: Deployment) -> Provider:
        name = f"{d.model}/{d.number}"
        if name not in self.providers:
            self.providers[name] = Provider(name_=name, calls=self.calls, bound=[])
        return self.providers[name]

    def breaks(self, name: str, error: Exception, after: int = 0) -> None:
        p = self.provider(next(d for d in failover.deployments() if f"{d.model}/{d.number}" == name))
        p.error, p.fail_after = error, after

    def answer(self) -> str:
        async def run() -> str:
            text = ""
            async for chunk in llm.chat_model().astream([HumanMessage("hi")]):
                text += chunk.text
            return text

        return async_to_sync(run)()

    def test_deployments_list_every_key_then_every_fallback(self):
        chain = failover.deployments()
        self.assertEqual(
            [d.label for d in chain], ["big (primary, key 1)", "big (primary, key 2)", "small (fallback-1, key 1)"]
        )
        self.assertNotIn("k1", repr(chain[0]))
        self.assertNotIn("k1", chain[0].id)

    def test_first_key_answers(self):
        self.assertEqual(self.answer(), "Hello there ")
        self.assertEqual(self.calls, ["big/1"])

    def test_rate_limited_key_hands_over_to_the_next_key_and_rests(self):
        self.breaks("big/1", rate_limited())
        self.assertEqual(self.answer(), "Hello there ")
        self.assertEqual(self.calls, ["big/1", "big/2"])
        # The next request skips the resting key straight away.
        self.calls.clear()
        self.answer()
        self.assertEqual(self.calls, ["big/2"])

    def test_every_primary_key_limited_falls_back_to_the_next_model(self):
        self.breaks("big/1", rate_limited())
        self.breaks("big/2", status_error(openai.InternalServerError, 503))
        self.assertEqual(self.answer(), "Hello there ")
        self.assertEqual(self.calls, ["big/1", "big/2", "small/1"])

    def test_resting_keys_are_still_tried_when_nothing_else_is_left(self):
        for name in ("big/1", "big/2", "small/1"):
            self.breaks(name, rate_limited())
        with self.assertRaises(openai.RateLimitError):
            self.answer()
        # Everything is resting now; the next request still tries them rather than giving up.
        self.providers["big/1"].error = None
        self.calls.clear()
        self.assertEqual(self.answer(), "Hello there ")
        self.assertEqual(self.calls, ["big/1"])

    def test_last_error_is_raised_when_everything_fails(self):
        self.breaks("big/1", rate_limited())
        self.breaks("big/2", rate_limited())
        self.breaks("small/1", status_error(openai.AuthenticationError, 401))
        with self.assertRaises(openai.AuthenticationError):
            self.answer()

    def test_no_switch_once_the_answer_has_started(self):
        self.breaks("big/1", status_error(openai.InternalServerError, 500), after=1)
        with self.assertRaises(openai.InternalServerError):
            self.answer()
        self.assertEqual(self.calls, ["big/1"])

    def test_bad_request_moves_on_without_resting_the_key(self):
        self.breaks("big/1", status_error(openai.BadRequestError, 400))
        self.assertEqual(self.answer(), "Hello there ")
        self.providers["big/1"].error = None
        self.calls.clear()
        self.answer()
        self.assertEqual(self.calls, ["big/1"])

    def test_tools_are_bound_on_every_key(self):
        self.breaks("big/1", rate_limited())
        model = llm.chat_model().bind_tools([{"type": "function", "function": {"name": "t", "parameters": {}}}])
        assert isinstance(model, FailoverChatModel)
        self.assertEqual(model.invoke([HumanMessage("hi")]).content, "Hello there ")
        self.assertTrue(self.providers["big/1"].bound and self.providers["big/2"].bound)

    def test_sync_invoke_fails_over_too(self):
        self.breaks("big/1", rate_limited())
        self.assertEqual(llm.chat_model().invoke([HumanMessage("hi")]).content, "Hello there ")
        self.assertEqual(self.calls, ["big/1", "big/2"])

    def test_cache_outage_does_not_stop_answers(self):
        self.breaks("big/1", rate_limited())
        with (
            mock.patch.object(failover.cache, "aget_many", side_effect=ConnectionError),
            mock.patch.object(failover.cache, "aset", side_effect=ConnectionError),
        ):
            self.assertEqual(self.answer(), "Hello there ")

    @override_settings(ASSISTANT_MAX_HISTORY=10, ASSISTANT_MAX_ITERATIONS=6)
    def test_agent_streams_each_word_once_after_a_failover(self):
        memory_module.memory = ConversationMemory()
        self.breaks("big/1", rate_limited())
        info = llm.ReplyInfo()

        async def collect() -> list[str]:
            messages = [{"role": "user", "content": "when is Merci available?"}]
            return [t async for t in llm.stream_reply("RULES", "CONTEXT", messages, info)]

        self.assertEqual("".join(async_to_sync(collect)()), "Hello there ")
        self.assertEqual(self.calls, ["big/1", "big/2"])

    @override_settings(LLM_MAX_WAIT=15)
    def test_waits_once_when_every_key_is_only_briefly_limited(self):
        for name in ("big/1", "big/2", "small/1"):
            self.breaks(name, rate_limited("2"))

        async def free_up(seconds: float) -> None:
            self.providers["big/2"].error = None

        with mock.patch.object(failover.asyncio, "sleep", side_effect=free_up) as sleep:
            self.assertEqual(self.answer(), "Hello there ")
        sleep.assert_called_once_with(2.0)
        self.assertEqual(self.calls[:3], ["big/1", "big/2", "small/1"])
        self.assertEqual(self.calls[-1], "big/2")

    @override_settings(LLM_MAX_WAIT=15)
    def test_long_limits_fail_without_waiting(self):
        for name in ("big/1", "big/2", "small/1"):
            self.breaks(name, rate_limited("3600"))
        with mock.patch.object(failover.asyncio, "sleep") as sleep, self.assertRaises(openai.RateLimitError):
            self.answer()
        sleep.assert_not_called()

    @override_settings(LLM_MAX_WAIT=15)
    def test_waits_only_once(self):
        for name in ("big/1", "big/2", "small/1"):
            self.breaks(name, rate_limited("1"))
        with mock.patch.object(failover.asyncio, "sleep") as sleep, self.assertRaises(openai.RateLimitError):
            self.answer()
        self.assertEqual(sleep.call_count, 1)
        self.assertEqual(len(self.calls), 6)

    @override_settings(LLM_MAX_WAIT=15)
    def test_sync_waits_once_when_every_key_is_only_briefly_limited(self):
        for name in ("big/1", "big/2", "small/1"):
            self.breaks(name, rate_limited("2"))

        def free_up(seconds: float) -> None:
            self.providers["big/1"].error = None

        with mock.patch.object(failover.time, "sleep", side_effect=free_up) as sleep:
            self.assertEqual(llm.chat_model().invoke([HumanMessage("hi")]).content, "Hello there ")
        sleep.assert_called_once_with(2.0)

    def test_sync_raises_the_last_error_when_everything_fails(self):
        for name in ("big/1", "big/2", "small/1"):
            self.breaks(name, status_error(openai.InternalServerError, 503))
        with self.assertRaises(openai.InternalServerError):
            llm.chat_model().invoke([HumanMessage("hi")])

    def test_sync_no_switch_once_the_answer_has_started(self):
        self.breaks("big/1", status_error(openai.InternalServerError, 500), after=1)
        with self.assertRaises(openai.InternalServerError):
            llm.chat_model().invoke([HumanMessage("hi")])
        self.assertEqual(self.calls, ["big/1"])

    def test_sync_cache_outage_does_not_stop_answers(self):
        self.breaks("big/1", rate_limited())
        with (
            mock.patch.object(failover.cache, "get_many", side_effect=ConnectionError),
            mock.patch.object(failover.cache, "set", side_effect=ConnectionError),
        ):
            self.assertEqual(llm.chat_model().invoke([HumanMessage("hi")]).content, "Hello there ")

    @override_settings(LLM_API_KEYS=[], LLM_FALLBACKS=[])
    def test_nothing_configured(self):
        with self.assertRaises(openai.APIConnectionError):
            self.answer()


@override_settings(LLM_COOLDOWN=60, LLM_BAD_KEY_COOLDOWN=900)
class RestSecondsTests(SimpleTestCase):
    def test_rate_limit_rests_for_retry_after_or_the_cooldown(self):
        self.assertEqual(failover.rest_seconds(rate_limited()), 60)
        self.assertEqual(failover.rest_seconds(rate_limited("120")), 120)
        self.assertEqual(failover.rest_seconds(rate_limited("999999")), failover.MAX_REST)

    def test_rejected_key_rests_longer(self):
        self.assertEqual(failover.rest_seconds(status_error(openai.AuthenticationError, 401)), 900)

    def test_bad_request_does_not_rest(self):
        self.assertIsNone(failover.rest_seconds(status_error(openai.BadRequestError, 400)))

    def test_timeouts_rest_for_the_cooldown(self):
        self.assertEqual(failover.rest_seconds(openai.APITimeoutError(request=REQUEST)), 60)


class RetryAfterTests(SimpleTestCase):
    def test_header(self):
        self.assertEqual(failover.retry_after(rate_limited("7")), 7.0)

    def test_groq_message(self):
        groq = "Rate limit reached ... on tokens per minute (TPM): Limit 8000. Please try again in 7.425s. Need more"
        self.assertAlmostEqual(failover.retry_after(rate_limited(message=groq)) or 0, 7.425)
        self.assertEqual(failover.retry_after(rate_limited(message="Please try again in 2m5.5s.")), 125.5)
        self.assertEqual(failover.retry_after(rate_limited(message="Please try again in 350ms.")), 0.35)

    def test_not_a_rate_limit(self):
        self.assertIsNone(failover.retry_after(status_error(openai.InternalServerError, 500)))
        self.assertIsNone(failover.retry_after(rate_limited()))


@override_settings(
    LLM_API_KEYS=["k1"], LLM_MODEL="big", LLM_FALLBACKS=[], ASSISTANT_MAX_HISTORY=10, ASSISTANT_MAX_ITERATIONS=6
)
class RealClientTests(SimpleTestCase):
    """The real ChatOpenAI, with only its HTTP stream faked."""

    def test_agent_streams_each_word_once(self):
        memory_module.memory = ConversationMemory()

        async def fake_astream(self: Any, messages: Any, stop: Any = None, run_manager: Any = None, **kw: Any):
            for word in ("Hello ", "there"):
                chunk = ChatGenerationChunk(message=AIMessageChunk(content=word))
                if run_manager:
                    await run_manager.on_llm_new_token(word, chunk=chunk)
                yield chunk

        async def collect() -> list[str]:
            messages = [{"role": "user", "content": "hi"}]
            return [t async for t in llm.stream_reply("RULES", "CONTEXT", messages, llm.ReplyInfo())]

        with mock.patch.object(ChatOpenAI, "_astream", fake_astream):
            self.assertEqual(async_to_sync(collect)(), ["Hello ", "there"])


class GeminiTests(SimpleTestCase):
    def payload(self, base_url: str) -> dict:
        deployment = Deployment("fallback-2", "gemini-3.5-flash", base_url, 1, "key")
        model = failover.model_for(deployment, 0.2, 512, 30.0, "low")
        call = AIMessage("", tool_calls=[{"name": "current_time", "args": {}, "id": "call-1"}])
        tool = {"role": "tool", "tool_call_id": "call-1", "content": "20:40"}
        return model._get_request_payload([HumanMessage("time?"), call, tool])

    def test_gemini_tool_calls_carry_the_signature_placeholder(self):
        payload = self.payload("https://generativelanguage.googleapis.com/v1beta/openai/")
        call = payload["messages"][1]["tool_calls"][0]
        self.assertEqual(call["extra_content"], failover.SKIP_SIGNATURE)

    def test_other_providers_are_left_alone(self):
        payload = self.payload("https://api.groq.com/openai/v1")
        self.assertNotIn("extra_content", payload["messages"][1]["tool_calls"][0])


class FallbackSettingsTests(SimpleTestCase):
    """LLM_FALLBACK_<n>_* parsing: the primary keys never leave the primary provider."""

    def fallbacks(self, **variables: str) -> list[dict]:
        from config.settings import base

        groq = "https://api.groq.com/openai/v1"
        with (
            mock.patch.dict(os.environ, variables),
            mock.patch.multiple(base, LLM_BASE_URL=groq, LLM_API_KEYS=["groq-key"]),
        ):
            return base._fallbacks()

    def test_same_provider_reuses_the_primary_keys(self):
        found = self.fallbacks(LLM_FALLBACK_1_MODEL="openai/gpt-oss-20b")
        self.assertEqual(found[0]["api_keys"], ["groq-key"])
        self.assertEqual(found[0]["base_url"], "https://api.groq.com/openai/v1")

    def test_another_provider_never_gets_the_primary_keys(self):
        found = self.fallbacks(
            LLM_FALLBACK_1_MODEL="google/gemma-4-31b-it:free", LLM_FALLBACK_1_BASE_URL="https://openrouter.ai/api/v1"
        )
        self.assertEqual(found[0]["api_keys"], [])

    def test_another_provider_uses_its_own_keys(self):
        found = self.fallbacks(
            LLM_FALLBACK_1_MODEL="gemini-3.5-flash-lite",
            LLM_FALLBACK_1_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai/",
            LLM_FALLBACK_1_API_KEYS="g1, g2",
        )
        self.assertEqual(found[0]["api_keys"], ["g1", "g2"])

    @override_settings(
        LLM_MODEL="big",
        LLM_API_KEYS=["groq-key"],
        LLM_FALLBACKS=[{"model": "other", "base_url": "https://openrouter.ai/api/v1", "api_keys": []}],
    )
    def test_a_fallback_without_keys_is_left_out(self):
        self.assertEqual([d.model for d in failover.deployments()], ["big"])
