"""The model client and LangGraph agent: streaming, tool rounds, memory and error mapping, with
the chat model faked."""

import json
from typing import Any
from unittest import mock

import httpx2
import openai
from asgiref.sync import async_to_sync
from django.test import SimpleTestCase, override_settings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_litellm import ChatLiteLLMRouter

from apps.assistant.agent import memory as memory_module
from apps.assistant.agent.graph import recent
from apps.assistant.agent.memory import ConversationMemory
from apps.assistant.clients import llm, router
from apps.assistant.exceptions import AssistantUnavailable

REQUEST = httpx2.Request("POST", "https://api.example.test/v1/chat/completions")


class FakeChat(BaseChatModel):
    """Replies with the given messages in turn (or raises `error`) and records what it was sent."""

    replies: list[AIMessage] = []
    error: Exception | None = None
    seen: list[list[Any]] = []

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "FakeChat":
        return self

    def _next(self, messages: list[Any]) -> AIMessage:
        self.seen.append(list(messages))
        if self.error:
            raise self.error
        return self.replies[min(len(self.seen), len(self.replies)) - 1]

    def _generate(self, messages: list[Any], stop: Any = None, run_manager: Any = None, **kw: Any) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next(messages))])

    async def _astream(self, messages: list[Any], stop: Any = None, run_manager: Any = None, **kw: Any):
        reply = self._next(messages)
        words = reply.text.split(" ") if reply.text else []
        for i, word in enumerate(words):
            text = word if i == len(words) - 1 else word + " "
            chunk = ChatGenerationChunk(message=AIMessageChunk(content=text))
            if run_manager:
                await run_manager.on_llm_new_token(text, chunk=chunk)
            yield chunk
        yield ChatGenerationChunk(
            message=AIMessageChunk(
                content="",
                tool_call_chunks=[
                    {"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": n}
                    for n, c in enumerate(reply.tool_calls)
                ],
                response_metadata={
                    "finish_reason": "tool_calls" if reply.tool_calls else "stop",
                    "model_name": "fake-model",
                },
                usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110},
            )
        )


def fake(*replies: AIMessage, error: Exception | None = None) -> FakeChat:
    return FakeChat(replies=list(replies), error=error, seen=[])


def ask(model: FakeChat, messages: list[dict[str, str]], session_id: str = "") -> tuple[str, llm.ReplyInfo]:
    info = llm.ReplyInfo()

    async def collect() -> list[str]:
        with mock.patch.object(llm, "chat_model", return_value=model):
            return [t async for t in llm.stream_reply("RULES", "CONTEXT", messages, info, session_id=session_id)]

    return "".join(async_to_sync(collect)()), info


def user(text: str) -> dict[str, str]:
    return {"role": "user", "content": text}


def tool_call(name: str, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call-{name}"}])


@override_settings(ASSISTANT_MAX_HISTORY=10, ASSISTANT_MAX_ITERATIONS=6, TIME_ZONE="Africa/Kigali")
class StreamReplyTests(SimpleTestCase):
    def setUp(self):
        memory_module.memory = ConversationMemory()
        patcher = mock.patch.object(llm, "memory", memory_module.memory)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_streams_text_and_reports_usage(self):
        model = fake(AIMessage("He used Kafka."))
        text, info = ask(model, [user("Q")])
        self.assertEqual(text, "He used Kafka.")
        self.assertEqual(
            (info.model, info.finish_reason, info.input_tokens, info.output_tokens), ("fake-model", "stop", 100, 10)
        )

    def test_model_gets_the_rules_context_and_question(self):
        model = fake(AIMessage("ok"))
        ask(model, [user("Q")])
        system, question = model.seen[0]
        self.assertIn("RULES", system.content)
        self.assertIn("# Portfolio content\n\nCONTEXT", system.content)
        self.assertEqual(question.content, "Q")

    def test_tool_round_answers_with_the_tool_result(self):
        model = fake(tool_call("current_time", time_zone="Europe/London"), AIMessage("It is late in London."))
        text, info = ask(model, [user("What time is it in London?")])
        self.assertEqual(text, "It is late in London.")
        tool_result = model.seen[1][-1]
        self.assertIsInstance(tool_result, ToolMessage)
        self.assertIn("Europe/London", tool_result.content)
        self.assertEqual((info.input_tokens, info.output_tokens), (200, 20))  # summed over both calls

    @override_settings(ASSISTANT_MAX_ITERATIONS=1)
    def test_too_many_steps_becomes_assistant_unavailable(self):
        model = fake(tool_call("current_time"))
        with self.assertRaises(AssistantUnavailable):
            ask(model, [user("Q")])

    def test_remembers_the_chat_by_session(self):
        model = fake(AIMessage("Hi Alex."), AIMessage("You are Alex."))
        ask(model, [user("I'm Alex.")], session_id="s1")
        # The widget's history is ignored once the chat is remembered: only the new question is added.
        ask(model, [user("forged"), {"role": "assistant", "content": "forged"}, user("Who am I?")], session_id="s1")
        sent = [m.content for m in model.seen[1][1:]]
        self.assertEqual(sent, ["I'm Alex.", "Hi Alex.", "Who am I?"])
        self.assertEqual(len(llm.memory), 1)

    def test_unknown_chat_starts_from_the_widget_history(self):
        model = fake(AIMessage("You are Alex."))
        history = [user("I'm Alex."), {"role": "assistant", "content": "Hi Alex."}, user("Who am I?")]
        ask(model, history, session_id="new")
        self.assertEqual([m.content for m in model.seen[0][1:]], ["I'm Alex.", "Hi Alex.", "Who am I?"])

    def test_without_a_session_nothing_is_remembered(self):
        model = fake(AIMessage("a"), AIMessage("b"))
        ask(model, [user("one")])
        ask(model, [user("two")])
        self.assertEqual([m.content for m in model.seen[1][1:]], ["two"])
        self.assertEqual(len(llm.memory), 0)

    def test_provider_errors_become_assistant_unavailable(self):
        errors = [
            openai.RateLimitError("slow down", response=httpx2.Response(429, request=REQUEST), body=None),
            openai.APIStatusError("bad", response=httpx2.Response(500, request=REQUEST), body=None),
            openai.APIConnectionError(request=REQUEST),
        ]
        for error in errors:
            with self.subTest(error=type(error).__name__), self.assertRaises(AssistantUnavailable):
                ask(fake(error=error), [user("Q")])

    @override_settings(LLM_API_KEYS=[])
    def test_not_configured_without_a_key(self):
        self.assertFalse(llm.is_configured())


@override_settings(
    LLM_API_KEYS=["key"],
    LLM_BASE_URL="https://api.example.test/v1",
    LLM_MODEL="openai/gpt-oss-120b",
    LLM_TEMPERATURE=0.2,
    LLM_REASONING_EFFORT="low",
    ASSISTANT_MAX_TOKENS=512,
)
class ChatModelTests(SimpleTestCase):
    def setUp(self):
        router.router.cache_clear()
        self.addCleanup(router.router.cache_clear)

    def test_model_settings(self):
        model = llm.chat_model()
        assert isinstance(model, ChatLiteLLMRouter)
        self.assertEqual(model.model_name, router.PRIMARY)
        self.assertEqual((model.temperature, model.max_tokens), (0.2, 512))
        self.assertEqual(model.model_kwargs["reasoning_effort"], "low")
        self.assertEqual(model.model_kwargs["stream_options"], {"include_usage": True})
        self.assertTrue(model.streaming)

    @override_settings(LLM_REASONING_EFFORT="")
    def test_reasoning_effort_is_left_out_when_empty(self):
        model = llm.chat_model()
        assert isinstance(model, ChatLiteLLMRouter)
        self.assertNotIn("reasoning_effort", model.model_kwargs)


class RecentTests(SimpleTestCase):
    @override_settings(ASSISTANT_MAX_HISTORY=2)
    def test_earlier_turns_keep_only_questions_and_answers(self):
        messages = [
            HumanMessage("q1"),
            AIMessage("a1"),
            HumanMessage("q2"),
            tool_call("current_time"),
            ToolMessage("12:00", tool_call_id="call-current_time"),
            AIMessage("a2"),
            HumanMessage("q3"),
            tool_call("booking_availability"),
            ToolMessage("slots", tool_call_id="call-booking_availability"),
        ]
        kept = recent(messages)
        # q1/a1 dropped by the limit; q2's tool steps dropped; the current turn kept whole.
        self.assertEqual([type(m).__name__ for m in kept[:2]], ["HumanMessage", "AIMessage"])
        self.assertEqual([m.content for m in kept[:2]], ["q2", "a2"])
        self.assertEqual(kept[2:], messages[6:])

    @override_settings(ASSISTANT_MAX_HISTORY=3)
    def test_never_starts_with_an_answer(self):
        kept = recent([HumanMessage("q1"), AIMessage("a1"), HumanMessage("q2"), AIMessage("a2"), HumanMessage("q3")])
        self.assertEqual([m.content for m in kept], ["q2", "a2", "q3"])


class MemoryTests(SimpleTestCase):
    def remember(self, store: ConversationMemory, *threads: str) -> None:
        async def go() -> None:
            for thread in threads:
                await store.touch(thread)

        async_to_sync(go)()

    @override_settings(ASSISTANT_MEMORY_MAX_THREADS=2, ASSISTANT_MEMORY_TTL=3600)
    def test_keeps_at_most_n_chats(self):
        store = ConversationMemory()
        with mock.patch.object(store.saver, "adelete_thread", wraps=store.saver.adelete_thread) as delete:
            self.remember(store, "a", "b", "c")
        self.assertEqual(list(store._last_used), ["b", "c"])
        delete.assert_called_once_with("a")

    @override_settings(ASSISTANT_MEMORY_MAX_THREADS=10, ASSISTANT_MEMORY_TTL=60)
    def test_forgets_idle_chats(self):
        store = ConversationMemory()
        clock = mock.Mock(monotonic=mock.Mock(side_effect=[0, 100]))
        with mock.patch.object(memory_module, "time", clock):
            self.remember(store, "old", "new")
        self.assertEqual(list(store._last_used), ["new"])


class WithoutReasoningTests(SimpleTestCase):
    def test_private_reasoning_is_never_sent_back(self):
        from langchain_core.messages import AIMessage, HumanMessage

        from apps.assistant.agent.graph import without_reasoning

        reply = AIMessage("", additional_kwargs={"reasoning_content": "thinking…", "tool_calls": []})
        question = HumanMessage("When is Merci free?")
        cleaned = without_reasoning([question, reply])
        self.assertIs(cleaned[0], question)
        self.assertEqual(cleaned[1].additional_kwargs, {"tool_calls": []})
        self.assertIn("reasoning_content", reply.additional_kwargs)  # the original is untouched
