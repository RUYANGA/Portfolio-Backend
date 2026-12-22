"""The LiteLLM router: key rotation, the fallback chain, and failover on rate limits (no network)."""

import asyncio

from django.test import SimpleTestCase, override_settings
from langchain_core.messages import HumanMessage
from langchain_litellm import ChatLiteLLMRouter
from litellm import Router

from apps.assistant.clients import router

GROQ = "https://api.groq.com/openai/v1"
FALLBACKS = [
    {"model": "openai/gpt-oss-20b", "base_url": GROQ, "api_keys": ["groq-1", "groq-2"]},
    {"model": "meta-llama/llama-3.3-70b-instruct", "base_url": "https://openrouter.ai/api/v1", "api_keys": ["or-1"]},
]


@override_settings(LLM_MODEL="openai/gpt-oss-120b", LLM_BASE_URL=GROQ, LLM_API_KEYS=["groq-1", "groq-2"])
class ChainTests(SimpleTestCase):
    def setUp(self):
        router.router.cache_clear()
        self.addCleanup(router.router.cache_clear)

    def test_one_deployment_per_key(self):
        deployments = router.model_list(router.targets())
        self.assertEqual([d["model_info"]["id"] for d in deployments], ["primary-key-1", "primary-key-2"])
        self.assertEqual(
            deployments[0]["litellm_params"],
            {"model": "openai/openai/gpt-oss-120b", "api_key": "groq-1", "api_base": GROQ},
        )

    @override_settings(LLM_FALLBACKS=FALLBACKS)
    def test_fallbacks_are_tried_in_order(self):
        chain = router.targets()
        self.assertEqual([t.group for t in chain], ["primary", "fallback-1", "fallback-2"])
        self.assertEqual(router.fallback_order(chain), [{"primary": ["fallback-1", "fallback-2"]}])
        other = router.model_list(chain)[-1]["litellm_params"]
        self.assertEqual(other["api_base"], "https://openrouter.ai/api/v1")
        self.assertEqual(other["model"], "openai/meta-llama/llama-3.3-70b-instruct")

    @override_settings(LLM_FALLBACKS=[{"model": "openai/gpt-oss-20b", "base_url": GROQ, "api_keys": []}])
    def test_targets_without_keys_are_left_out(self):
        self.assertEqual([t.group for t in router.targets()], ["primary"])
        self.assertEqual(router.fallback_order(router.targets()), [])

    @override_settings(LLM_ROUTER_COOLDOWN=45, LLM_ROUTER_RETRIES=2, LLM_ROUTER_ALLOWED_FAILS=3)
    def test_router_is_built_once_per_process_with_the_settings(self):
        first = router.router()
        self.assertIs(first, router.router())
        self.assertEqual((first.cooldown_time, first.num_retries, first.allowed_fails), (45, 2, 3))
        policy = first.retry_policy
        assert policy is not None
        self.assertEqual((policy.RateLimitErrorRetries, policy.TimeoutErrorRetries), (0, 2))

    def test_model_name_drops_the_litellm_prefix(self):
        self.assertEqual(router.model_name("openai/openai/gpt-oss-20b"), "openai/gpt-oss-20b")


def deployment(group: str, answer: str) -> dict:
    return {"model_name": group, "litellm_params": {"model": "openai/m", "api_key": "k", "mock_response": answer}}


async def ask(chat: ChatLiteLLMRouter) -> tuple[str, str]:
    text, model = "", ""
    async for chunk in chat.astream([HumanMessage("Hi")]):
        text += chunk.content if isinstance(chunk.content, str) else ""
        model = chunk.response_metadata.get("model_name") or model
    return text, model


class FailoverTests(SimpleTestCase):
    """LiteLLM's mock responses stand in for the providers: nothing leaves the machine."""

    def test_rate_limited_keys_fall_back_to_the_next_model(self):
        limited = "litellm.RateLimitError"
        mock = Router(
            model_list=[
                deployment("primary", limited),
                deployment("primary", limited),
                deployment("fallback-1", "Hello!"),
            ],
            fallbacks=[{"primary": ["fallback-1"]}],
            num_retries=0,
        )
        text, _ = asyncio.run(ask(ChatLiteLLMRouter(router=mock, model_name="primary", streaming=True)))
        self.assertEqual(text, "Hello!")

    def test_when_everything_fails_the_error_is_one_the_client_handles(self):
        import openai

        mock = Router(model_list=[deployment("primary", "litellm.RateLimitError")], num_retries=0)
        with self.assertRaises(openai.RateLimitError):
            asyncio.run(ask(ChatLiteLLMRouter(router=mock, model_name="primary", streaming=True)))
