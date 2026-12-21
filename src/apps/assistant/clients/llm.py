"""
The call to the language model: a LangGraph agent (see apps.assistant.agent) over any
OpenAI-compatible API (Groq by default), through LangChain's ChatOpenAI.

Runs on the server only: the API key is read from settings and never reaches the browser. Async,
so the answer streams to the visitor under ASGI instead of being buffered.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, cast

import openai
from django.conf import settings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.errors import GraphRecursionError

from apps.assistant.agent.graph import AGENT, build_graph
from apps.assistant.agent.memory import memory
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


def chat_model() -> BaseChatModel:
    options: dict[str, Any] = {}
    if settings.LLM_REASONING_EFFORT:  # reasoning models such as gpt-oss: think briefly for short Q&A
        options["reasoning_effort"] = settings.LLM_REASONING_EFFORT
    return ChatOpenAI(
        model=settings.LLM_MODEL,
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL or None,
        temperature=settings.LLM_TEMPERATURE,
        max_completion_tokens=settings.ASSISTANT_MAX_TOKENS,
        timeout=settings.ASSISTANT_TIMEOUT,
        max_retries=1,
        streaming=True,
        stream_usage=True,
        **options,
    )


def as_messages(messages: list[dict[str, str]]) -> list[BaseMessage]:
    return [HumanMessage(m["content"]) if m["role"] == "user" else AIMessage(m["content"]) for m in messages]


async def stream_reply(
    system: str,
    context: str,
    messages: list[dict[str, str]],
    info: ReplyInfo,
    session_id: str = "",
    time_zone: str = "",
) -> AsyncIterator[str]:
    """Yield the answer's text as it is generated; `info` is filled in at the end.

    With a session id the chat is remembered in memory: only the new question is added to what
    the agent already holds. If this process doesn't know the chat (restart, another worker), it
    starts from the history the widget sent.
    """
    remembered = bool(session_id)
    graph = build_graph(chat_model(), memory.saver if remembered else None)
    config: RunnableConfig = {
        "configurable": {
            "instructions": f"{system}\n\n# Portfolio content\n\n{context}",
            "time_zone": time_zone,  # the visitor's, for tools that show times
        },
        "recursion_limit": 2 * settings.ASSISTANT_MAX_ITERATIONS + 1,
    }
    new = as_messages(messages)
    if remembered:
        config["configurable"]["thread_id"] = session_id
        await memory.touch(session_id)
        state = await graph.aget_state(config)
        if state.values.get("messages"):
            new = new[-1:]
    try:
        async for item in graph.astream({"messages": new}, config, stream_mode="messages"):
            chunk, meta = cast(tuple[BaseMessage, dict[str, Any]], item)
            if meta.get("langgraph_node") != AGENT or not isinstance(chunk, AIMessageChunk):
                continue
            if isinstance(chunk.content, str) and chunk.content:
                yield chunk.content
            details = chunk.response_metadata
            info.model = details.get("model_name") or info.model
            info.finish_reason = details.get("finish_reason") or info.finish_reason
            if chunk.usage_metadata:  # summed over every model call in the turn
                info.input_tokens = (info.input_tokens or 0) + chunk.usage_metadata["input_tokens"]
                info.output_tokens = (info.output_tokens or 0) + chunk.usage_metadata["output_tokens"]
    except GraphRecursionError as exc:
        logger.warning("Assistant: the agent used more than %s steps", settings.ASSISTANT_MAX_ITERATIONS)
        raise AssistantUnavailable from exc
    except openai.RateLimitError as exc:
        logger.warning("Assistant: the model provider's rate limit was reached: %s", exc.message)
        raise AssistantUnavailable from exc
    except openai.APIStatusError as exc:
        logger.error("Assistant: model API error %s: %s", exc.status_code, exc.message)
        raise AssistantUnavailable from exc
    except openai.APIConnectionError as exc:
        logger.error("Assistant: couldn't reach the model API: %s", exc)
        raise AssistantUnavailable from exc
