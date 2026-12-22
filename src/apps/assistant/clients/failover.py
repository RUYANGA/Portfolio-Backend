"""
Failover across API keys and models, so one rate-limited key or a provider outage doesn't take the
assistant down.

- The primary model is called with one key at a time from LLM_API_KEY + LLM_API_KEYS, rotating so
  the load is spread across every key.
- A key that fails rests: a 429 for the time the provider asks (Retry-After) or LLM_COOLDOWN
  seconds, a rejected key (401/403) or missing model (404) for LLM_BAD_KEY_COOLDOWN, timeouts and
  5xx for LLM_COOLDOWN. Resting keys are kept in the cache (Redis in production), so every worker
  skips them, and are only tried again when nothing else is left.
- When every primary key has failed, LLM_FALLBACK_1 … LLM_FALLBACK_5 are tried in order: another
  model, or another OpenAI-compatible provider with its own keys.
- Errors are never retried on the same key: the next key or model answers at once. Only when every
  key has failed and one of them is just briefly rate limited (at most LLM_MAX_WAIT seconds, as a
  tokens-per-minute limit is) does it wait that long and try them all once more.
- Once an answer has started streaming it is never switched (the visitor would see two answers).

Built on LangChain's ChatOpenAI, so it adds no heavy dependency (LiteLLM costs ~270 MB per process).
"""

from __future__ import annotations

import asyncio
import functools
import hashlib
import itertools
import logging
import math
import re
import time
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx2
import openai
from django.conf import settings
from django.core.cache import cache
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.chat_models import agenerate_from_stream, generate_from_stream
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI
from pydantic import ConfigDict, SecretStr

logger = logging.getLogger(__name__)

PRIMARY = "primary"
REST_KEY = "assistant:llm-resting:{}"
MAX_REST = 24 * 3600  # a daily quota can ask for hours; never rest longer than a day


@dataclass(frozen=True)
class Deployment:
    """One model at one endpoint with one key."""

    group: str
    model: str
    base_url: str
    number: int  # which key of the group, from 1
    api_key: str = field(repr=False)

    @property
    def id(self) -> str:
        """Stable and safe to log or store: the key itself never appears."""
        digest = hashlib.sha256(f"{self.model}|{self.base_url}|{self.api_key}".encode()).hexdigest()[:10]
        return f"{self.group}-{self.number}-{digest}"

    @property
    def label(self) -> str:
        return f"{self.model} ({self.group}, key {self.number})"


def deployments() -> list[Deployment]:
    """Every primary key, then every fallback's keys, in the configured order."""
    groups = [(PRIMARY, settings.LLM_MODEL, settings.LLM_BASE_URL, settings.LLM_API_KEYS)]
    for n, fallback in enumerate(settings.LLM_FALLBACKS, start=1):
        groups.append((f"fallback-{n}", fallback["model"], fallback["base_url"], fallback["api_keys"]))
    return [
        Deployment(group, model, base_url or "", number, key)
        for group, model, base_url, keys in groups
        if model
        for number, key in enumerate(keys, start=1)
    ]


_turn = itertools.count()  # rotates the primary keys from one request to the next


def rotated(chain: list[Deployment]) -> list[Deployment]:
    primary = [d for d in chain if d.group == PRIMARY]
    rest = [d for d in chain if d.group != PRIMARY]
    if primary:
        start = next(_turn) % len(primary)
        primary = primary[start:] + primary[:start]
    return primary + rest


def ready_first(chain: list[Deployment], resting: set[str]) -> list[Deployment]:
    """Keys that aren't resting, in order; resting ones last, rather than not answering at all."""
    return [d for d in chain if d.id not in resting] + [d for d in chain if d.id in resting]


def rest_seconds(error: openai.APIError) -> int | None:
    """How long a key should rest after this error; None when the key isn't to blame."""
    if isinstance(error, openai.RateLimitError):
        asked = math.ceil(retry_after(error) or 0)
        return min(MAX_REST, max(asked, settings.LLM_COOLDOWN))
    if isinstance(error, (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError)):
        return settings.LLM_BAD_KEY_COOLDOWN
    if isinstance(error, openai.BadRequestError):
        return None  # this request, not the key: try the next one but don't rest this one
    return settings.LLM_COOLDOWN  # timeouts, connection errors, 5xx


def describe(error: BaseException) -> str:
    status = getattr(error, "status_code", None)
    return f"{type(error).__name__}{f' {status}' if status else ''}"


GEMINI_HOST = "generativelanguage.googleapis.com"
# Gemini 3 rejects a tool call sent back without the "thought signature" it was given. LangChain
# doesn't keep it, and after a failover the call may come from another model that never had one,
# so every earlier tool call carries Google's documented placeholder that skips the check.
SKIP_SIGNATURE = {"google": {"thought_signature": "skip_thought_signature_validator"}}


class GeminiChatOpenAI(ChatOpenAI):
    """ChatOpenAI for Gemini's OpenAI-compatible endpoint."""

    def _get_request_payload(self, input_: Any, *, stop: list[str] | None = None, **kwargs: Any) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        for message in payload.get("messages", []):
            for call in message.get("tool_calls") or []:
                call.setdefault("extra_content", SKIP_SIGNATURE)
        return payload


@functools.lru_cache(maxsize=64)
def model_for(deployment: Deployment, temperature: float, max_tokens: int, timeout: float, effort: str) -> ChatOpenAI:
    """One client per key and model, reused across requests (keeps HTTP connections warm)."""
    options: dict[str, Any] = {"reasoning_effort": effort} if effort else {}
    cls = GeminiChatOpenAI if GEMINI_HOST in deployment.base_url else ChatOpenAI
    return cls(
        model=deployment.model,
        api_key=SecretStr(deployment.api_key),
        base_url=deployment.base_url or None,
        temperature=temperature,
        max_completion_tokens=max_tokens,
        timeout=timeout,
        max_retries=0,  # never wait on a failing key: the next one answers instead
        streaming=True,
        stream_usage=True,
        **options,
    )


def client(deployment: Deployment) -> ChatOpenAI:
    return model_for(
        deployment,
        settings.LLM_TEMPERATURE,
        settings.ASSISTANT_MAX_TOKENS,
        settings.ASSISTANT_TIMEOUT,
        settings.LLM_REASONING_EFFORT or "",
    )


class FailoverChatModel(BaseChatModel):
    """A chat model that answers through the first key and model that works."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    chain: list[Deployment]
    tools: list[Any] = []
    tool_options: dict[str, Any] = {}
    streaming: bool = True

    @property
    def _llm_type(self) -> str:
        return "failover"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Runnable:
        return self.model_copy(update={"tools": list(tools), "tool_options": kwargs})

    def _inner(self, deployment: Deployment, kwargs: dict[str, Any]) -> tuple[BaseChatModel, dict[str, Any]]:
        """
        The key's client and the request options (tools included). Its raw `_stream`/`_astream` are
        called, not `stream`/`astream`: those would report every token to the agent's callbacks a
        second time (this model already does), and the visitor would see each word twice.
        """
        model = client(deployment)
        if not self.tools:
            return model, kwargs
        bound = model.bind_tools(self.tools, **self.tool_options)
        return model, {**getattr(bound, "kwargs", {}), **kwargs}

    # ---------- async (what the agent uses) ----------

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        for attempt in range(2):
            outcome = Outcome()
            async for chunk in self._apass(outcome, messages, stop, **kwargs):
                yield chunk
            if outcome.answered:
                return
            pause = outcome.pause() if attempt == 0 else None
            if pause is None:
                break
            logger.warning("Assistant: every key is rate limited; waiting %.1fs and trying again", pause)
            await asyncio.sleep(pause)
        raise outcome.error()

    async def _apass(
        self, outcome: Outcome, messages: list[BaseMessage], stop: list[str] | None, **kwargs: Any
    ) -> AsyncIterator[ChatGenerationChunk]:
        """Tries each key and model in turn until one answers."""
        for deployment in ready_first(rotated(self.chain), await _aresting(self.chain)):
            started = False
            try:
                model, options = self._inner(deployment, kwargs)
                async for chunk in model._astream(messages, stop=stop, **options):
                    started = True
                    yield chunk
            except openai.APIError as error:
                if started:
                    raise
                seconds = outcome.failed(deployment, error)
                if seconds:
                    await _arest(deployment, error, seconds)
                continue
            outcome.succeeded(deployment)
            return

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return await agenerate_from_stream(self._astream(messages, stop, run_manager, **kwargs))

    # ---------- sync (same behaviour, for completeness) ----------

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        for attempt in range(2):
            outcome = Outcome()
            yield from self._pass(outcome, messages, stop, **kwargs)
            if outcome.answered:
                return
            pause = outcome.pause() if attempt == 0 else None
            if pause is None:
                break
            logger.warning("Assistant: every key is rate limited; waiting %.1fs and trying again", pause)
            time.sleep(pause)
        raise outcome.error()

    def _pass(
        self, outcome: Outcome, messages: list[BaseMessage], stop: list[str] | None, **kwargs: Any
    ) -> Iterator[ChatGenerationChunk]:
        for deployment in ready_first(rotated(self.chain), _resting(self.chain)):
            started = False
            try:
                model, options = self._inner(deployment, kwargs)
                for chunk in model._stream(messages, stop=stop, **options):
                    started = True
                    yield chunk
            except openai.APIError as error:
                if started:
                    raise
                seconds = outcome.failed(deployment, error)
                if seconds:
                    _rest(deployment, error, seconds)
                continue
            outcome.succeeded(deployment)
            return

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return generate_from_stream(self._stream(messages, stop, run_manager, **kwargs))


@dataclass
class Outcome:
    """What happened in one pass over the keys."""

    answered: bool = False
    errors: list[openai.APIError] = field(default_factory=list)

    def failed(self, deployment: Deployment, error: openai.APIError) -> int | None:
        self.errors.append(error)
        seconds = rest_seconds(error)
        logger.warning(
            "Assistant: %s failed (%s); %s",
            deployment.label,
            describe(error),
            f"resting it {seconds}s and trying the next" if seconds else "trying the next",
        )
        return seconds

    def succeeded(self, deployment: Deployment) -> None:
        self.answered = True
        if self.errors:
            logger.info("Assistant: answered by %s after a failover", deployment.label)

    def pause(self) -> float | None:
        """
        Seconds to wait before one more pass, when some key is only briefly rate limited (a
        tokens-per-minute limit typically asks for a few seconds): a short wait beats an error.
        """
        waits = [wait for e in self.errors if (wait := retry_after(e)) is not None]
        shortest = min(waits, default=None)
        if shortest is None or shortest > settings.LLM_MAX_WAIT:
            return None
        return max(shortest, 0.5)

    def error(self) -> openai.APIError:
        if self.errors:
            return self.errors[-1]
        return openai.APIConnectionError(message="No model is configured.", request=_no_request())


TRY_AGAIN = re.compile(r"try again in (?:(\d+)m)?([\d.]+)(ms|s)\b")


def retry_after(error: openai.APIError) -> float | None:
    """How long a rate limit asks to wait, from the Retry-After header or Groq's message."""
    if not isinstance(error, openai.RateLimitError):
        return None
    header = error.response.headers.get("retry-after", "")
    try:
        return float(header)
    except ValueError:
        pass
    found = TRY_AGAIN.search(error.message or "")
    if not found:
        return None
    minutes, amount, unit = found.groups()
    seconds = float(amount) / (1000 if unit == "ms" else 1)
    return int(minutes or 0) * 60 + seconds


# The cache only steers the order: if it is down, every key is simply tried as if none were resting.


async def _aresting(chain: list[Deployment]) -> set[str]:
    try:
        found = await cache.aget_many([REST_KEY.format(d.id) for d in chain])
    except Exception:  # noqa: BLE001
        logger.warning("Assistant: couldn't read resting keys from the cache", exc_info=True)
        return set()
    return {key.split(":")[-1] for key in found}


async def _arest(deployment: Deployment, error: BaseException, seconds: int) -> None:
    try:
        await cache.aset(REST_KEY.format(deployment.id), describe(error), seconds)
    except Exception:  # noqa: BLE001
        logger.warning("Assistant: couldn't store a resting key in the cache", exc_info=True)


def _resting(chain: list[Deployment]) -> set[str]:
    try:
        found = cache.get_many([REST_KEY.format(d.id) for d in chain])
    except Exception:  # noqa: BLE001
        logger.warning("Assistant: couldn't read resting keys from the cache", exc_info=True)
        return set()
    return {key.split(":")[-1] for key in found}


def _rest(deployment: Deployment, error: BaseException, seconds: int) -> None:
    try:
        cache.set(REST_KEY.format(deployment.id), describe(error), seconds)
    except Exception:  # noqa: BLE001
        logger.warning("Assistant: couldn't store a resting key in the cache", exc_info=True)


def _no_request() -> httpx2.Request:
    return httpx2.Request("POST", "https://invalid.local/")
