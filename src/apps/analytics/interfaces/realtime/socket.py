"""
The dashboard's live WebSocket: wss://<api>/ws/analytics/?ticket=…

Only the site's own origins with a fresh staff ticket may connect. Each connection LISTENs for
events (page views, actions, new AI chats…), forwards them as they happen and sends a presence
snapshot every few seconds.
"""

import asyncio
import json
from typing import Any
from urllib.parse import parse_qs

from asgiref.sync import sync_to_async

from apps.analytics.services import live
from apps.analytics.services.live import Receive, Scope, Send


async def send_json(send: Send, data: dict[str, Any]) -> None:
    await send({"type": "websocket.send", "text": json.dumps(data, default=str)})


async def analytics_socket(scope: Scope, receive: Receive, send: Send) -> None:
    message = await receive()
    if message.get("type") != "websocket.connect":
        return
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
    ticket = parse_qs(scope.get("query_string", b"").decode()).get("ticket", [""])[0]
    if not live.origin_allowed(headers.get("origin", "")) or not await sync_to_async(live.ticket_user)(ticket):
        await send({"type": "websocket.close", "code": 4403})  # the dashboard fetches a new ticket
        return
    await send({"type": "websocket.accept"})

    queue: asyncio.Queue[str] = asyncio.Queue()
    listener = asyncio.create_task(live.listen(queue))
    closed = asyncio.Event()

    async def watch_client() -> None:
        while True:
            incoming = await receive()
            if incoming.get("type") == "websocket.disconnect":
                closed.set()
                return

    watcher = asyncio.create_task(watch_client())
    try:
        await send_json(send, await sync_to_async(live.presence_snapshot)())
        loop = asyncio.get_running_loop()
        next_presence = loop.time() + live.PRESENCE_EVERY
        while not closed.is_set():
            timeout = max(0.0, next_presence - loop.time())
            try:
                payload = await asyncio.wait_for(queue.get(), timeout=timeout)
            except asyncio.TimeoutError:
                await send_json(send, await sync_to_async(live.presence_snapshot)())
                next_presence = loop.time() + live.PRESENCE_EVERY
                continue
            await send({"type": "websocket.send", "text": payload})
            if json.loads(payload).get("type") in ("view", "leave"):  # someone arrived or left
                await send_json(send, await sync_to_async(live.presence_snapshot)())
                next_presence = loop.time() + live.PRESENCE_EVERY
    # Security lint (bandit B110): the client is gone or the socket broke.
    except Exception:  # noqa: BLE001  # nosec B110
        pass
    finally:
        listener.cancel()
        watcher.cancel()
