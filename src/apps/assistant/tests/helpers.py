"""Shared helpers for the assistant tests: a stand-in model and an SSE reader."""

import json
import warnings

from apps.assistant.exceptions import AssistantUnavailable

URL = "/api/assistant/chat/"


def fake_model(*chunks, finish_reason="stop", fail=False, calls=None):
    """Stand-in for llm.stream_reply that yields fixed text and records what it was sent."""

    async def stream_reply(system, context, messages, info):
        if calls is not None:
            calls.append({"system": system, "context": context, "messages": messages})
        if fail:
            raise AssistantUnavailable()
        for chunk in chunks:
            yield chunk
        info.model, info.finish_reason, info.input_tokens, info.output_tokens = "test-model", finish_reason, 1200, 40

    return stream_reply


def read_events(response) -> list[dict]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the sync test client consumes an async stream
        body = b"".join(response).decode()
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


def ask(client, question, history=(), session_id="tab-1", **extra):
    """Post a question the way the site's chat widget does, including its Accept header."""
    messages = [*history, {"role": "user", "content": question}]
    extra.setdefault("HTTP_ACCEPT", "text/event-stream")
    return client.post(URL, {"messages": messages, "session_id": session_id}, content_type="application/json", **extra)
