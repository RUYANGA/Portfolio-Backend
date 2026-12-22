"""
Errors raised inside the assistant. The API layer turns them into friendly messages.

Import them from here: from apps.assistant.exceptions import …
"""

from .base import AssistantError
from .llm import AssistantUnavailable

__all__ = ["AssistantError", "AssistantUnavailable"]
