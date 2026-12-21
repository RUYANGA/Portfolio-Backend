"""
Conversation memory: LangGraph's InMemorySaver keyed by the chat's session id, bounded so it can
run in a long-lived server process.

Memory is per process. It is lost on restart, and another worker won't have it, so the chat
widget still sends the recent history and the agent falls back to that when a thread is unknown.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict

from django.conf import settings
from langgraph.checkpoint.memory import InMemorySaver


class ConversationMemory:
    """An InMemorySaver that forgets idle chats and keeps at most N of them."""

    def __init__(self) -> None:
        self.saver = InMemorySaver()
        self._last_used: OrderedDict[str, float] = OrderedDict()
        self._lock = asyncio.Lock()

    async def touch(self, thread_id: str) -> None:
        """Mark a chat as used now, and forget chats that are idle or over the limit."""
        async with self._lock:
            now = time.monotonic()
            self._last_used[thread_id] = now
            self._last_used.move_to_end(thread_id)
            expired = [t for t, used in self._last_used.items() if now - used > settings.ASSISTANT_MEMORY_TTL]
            overflow = len(self._last_used) - len(expired) - settings.ASSISTANT_MEMORY_MAX_THREADS
            if overflow > 0:
                expired += [t for t in self._last_used if t not in expired][:overflow]
            for old in expired:
                self._last_used.pop(old, None)
                await self.saver.adelete_thread(old)

    def __len__(self) -> int:
        return len(self._last_used)


memory = ConversationMemory()
