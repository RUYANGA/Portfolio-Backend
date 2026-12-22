"""Answering one question: stream the model's reply as Server-Sent Events and log the exchange."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator

from asgiref.sync import sync_to_async
from django.conf import settings

from apps.assistant.clients import llm
from apps.assistant.constants import DECLINED, TRUNCATED_NOTE, UNAVAILABLE
from apps.assistant.exceptions import AssistantUnavailable
from apps.assistant.models import ChatLog
from apps.assistant.services.live import announce
from apps.assistant.services.visitor import Visitor

logger = logging.getLogger(__name__)


def event(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def answer_events(
    system: str,
    context: str,
    messages: list[dict[str, str]],
    session_id: str,
    visitor: Visitor | None = None,
) -> AsyncIterator[str]:
    visitor = visitor or Visitor()
    started = time.monotonic()
    info = llm.ReplyInfo()
    parts: list[str] = []
    outcome = ChatLog.Outcome.ANSWERED
    try:
        async for text in llm.stream_reply(
            system, context, messages, info, session_id=session_id, time_zone=visitor.time_zone
        ):
            parts.append(text)
            yield event({"type": "delta", "text": text})
        if info.finish_reason == "content_filter":
            outcome = ChatLog.Outcome.DECLINED
            parts.append(("\n\n" if parts else "") + DECLINED)
            yield event({"type": "delta", "text": parts[-1]})
        elif info.finish_reason == "length":
            outcome = ChatLog.Outcome.TRUNCATED
            parts.append(TRUNCATED_NOTE)
            yield event({"type": "delta", "text": TRUNCATED_NOTE})
        yield event({"type": "done"})
    except AssistantUnavailable:
        outcome = ChatLog.Outcome.ERROR
        yield event({"type": "error", "message": UNAVAILABLE})
    except Exception:  # noqa: BLE001 - never leave the visitor with a hanging stream
        logger.exception("Assistant: unexpected error while answering")
        outcome = ChatLog.Outcome.ERROR
        yield event({"type": "error", "message": UNAVAILABLE})
    finally:
        if settings.ASSISTANT_LOG_CHATS:
            await save_log(session_id, messages[-1]["content"], "".join(parts), outcome, info, started, visitor)


async def save_log(
    session_id: str,
    question: str,
    answer: str,
    outcome: str,
    info: llm.ReplyInfo,
    started: float,
    visitor: Visitor | None = None,
) -> None:
    visitor = visitor or Visitor()

    def record() -> None:
        log = ChatLog.objects.create(
            session_id=session_id,
            question=question,
            answer=answer,
            outcome=outcome,
            model=info.model or settings.LLM_MODEL,
            input_tokens=info.input_tokens,
            output_tokens=info.output_tokens,
            duration_ms=int((time.monotonic() - started) * 1000),
            country_code=visitor.country_code,
            country=visitor.country,
            city=visitor.city,
        )
        announce(log)  # the dashboard's AI chats page updates in real time

    try:
        await sync_to_async(record)()
    except Exception:  # noqa: BLE001 - logging is a bonus; it must not break the answer
        logger.exception("Assistant: couldn't save the chat log")
