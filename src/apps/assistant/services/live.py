"""
Real-time chat logs: every saved exchange is announced on the dashboard's live WebSocket.

It reuses the live analytics connection (/ws/analytics/, PostgreSQL NOTIFY), so there is no new
socket or service to run. The event says only which conversation changed and roughly where the
visitor was; the dashboard then loads the details through the staff-only admin API.
"""

from __future__ import annotations

from django.db import connection

from apps.analytics.services import live
from apps.assistant.models import ChatLog


def conversation_key(log: ChatLog) -> str:
    """The same key the admin API groups conversations by."""
    return log.session_id or f"log.{log.pk}"


def announce(log: ChatLog) -> None:
    """Tell open dashboards about a new chat log. Best effort, and only on PostgreSQL."""
    if connection.vendor != "postgresql":
        return
    live.publish(
        {
            "type": "chat",
            "id": log.pk,
            "key": conversation_key(log),
            "outcome": log.outcome,
            "country_code": log.country_code,
            "country": log.country,
            "city": log.city,
            "at": log.created_at,
        }
    )
