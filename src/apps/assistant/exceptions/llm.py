"""Errors from the language model provider."""

from .base import AssistantError


class AssistantUnavailable(AssistantError):
    """The model API couldn't be reached, hit its rate limit or returned an error."""
