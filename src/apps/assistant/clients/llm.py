"""
The call to the language model, through any OpenAI-compatible API (Groq by default).

Runs on the server only: the API key is read from settings and never reaches the browser. Async,
so the answer streams to the visitor under ASGI instead of being buffered.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import openai
from django.conf import settings

from apps.assistant.exceptions import AssistantUnavailable

logger = logging.getLogger(__name__)


@dataclass
class ReplyInfo:
    """Filled in once the answer has finished streaming."""

    model: str = ""
    # "stop" (complete), "length" (hit ASSISTANT_MAX_TOKENS) or "content_filter" (declined).
    finish_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


def is_configured() -> bool:
    return bool(settings.LLM_API_KEY and settings.LLM_MODEL)


async def stream_reply(
    system: str, context: str, messages: list[dict[str, str]], info: ReplyInfo
) -> AsyncIterator[str]:
    """Yield the answer's text as it is generated; `info` is filled in at the end."""
    client = openai.AsyncOpenAI(
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL or None,
        timeout=settings.ASSISTANT_TIMEOUT,
        max_retries=1,
    )
    chat: Any = [{"role": "system", "content": f"{system}\n\n# Portfolio content\n\n{context}"}, *messages]
    options: dict[str, Any] = {}
    if settings.LLM_REASONING_EFFORT:  # reasoning models such as gpt-oss: think briefly for short Q&A
        options["reasoning_effort"] = settings.LLM_REASONING_EFFORT
    try:
        stream = await client.chat.completions.create(
            model=settings.LLM_MODEL,
            messages=chat,
            temperature=settings.LLM_TEMPERATURE,
            max_completion_tokens=settings.ASSISTANT_MAX_TOKENS,
            stream=True,
            stream_options={"include_usage": True},
            **options,
        )
        async for chunk in stream:
            info.model = chunk.model or info.model
            if chunk.usage:
                info.input_tokens = chunk.usage.prompt_tokens
                info.output_tokens = chunk.usage.completion_tokens
            for choice in chunk.choices:
                if choice.delta and choice.delta.content:
                    yield choice.delta.content
                if choice.finish_reason:
                    info.finish_reason = choice.finish_reason
    except openai.RateLimitError as exc:
        logger.warning("Assistant: the model provider's rate limit was reached: %s", exc.message)
        raise AssistantUnavailable from exc
    except openai.APIStatusError as exc:
        logger.error("Assistant: model API error %s: %s", exc.status_code, exc.message)
        raise AssistantUnavailable from exc
    except openai.APIConnectionError as exc:
        logger.error("Assistant: couldn't reach the model API: %s", exc)
        raise AssistantUnavailable from exc
    finally:
        await client.close()
