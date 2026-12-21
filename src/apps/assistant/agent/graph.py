"""
The agent graph: START -> agent -> (tools -> agent)* -> END.

The system prompt and portfolio content are added on every model call rather than stored, so a
remembered chat always answers with the latest rules, time and content. Earlier turns are sent
as question and answer only (see recent()).
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from .tools import TOOLS

AGENT = "agent"


def recent(messages: list[Any]) -> list[Any]:
    """What the model sees of the chat: earlier turns as question and final answer only, the
    current turn in full (with its tool calls), capped at ASSISTANT_MAX_HISTORY earlier messages."""
    start = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=0)
    earlier = [
        m
        for m in messages[:start]
        if isinstance(m, HumanMessage) or (isinstance(m, AIMessage) and m.content and not m.tool_calls)
    ]
    limit = settings.ASSISTANT_MAX_HISTORY
    earlier = earlier[-limit:] if limit > 0 else []
    while earlier and not isinstance(earlier[0], HumanMessage):
        earlier = earlier[1:]
    return [*earlier, *messages[start:]]


def build_graph(model: BaseChatModel, checkpointer: BaseCheckpointSaver | None = None) -> CompiledStateGraph:
    tool_model = model.bind_tools(TOOLS)

    async def agent(state: MessagesState, config: RunnableConfig) -> dict[str, list[Any]]:
        instructions = config["configurable"]["instructions"]
        reply = await tool_model.ainvoke([SystemMessage(instructions), *recent(state["messages"])], config)
        return {"messages": [reply]}

    graph = StateGraph(MessagesState)
    graph.add_node(AGENT, agent)
    graph.add_node("tools", ToolNode(TOOLS))
    graph.add_edge(START, AGENT)
    graph.add_conditional_edges(AGENT, tools_condition)
    graph.add_edge("tools", AGENT)
    return graph.compile(checkpointer=checkpointer)
