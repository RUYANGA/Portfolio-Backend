"""Errors raised inside the assistant. The API layer turns them into friendly messages."""


class AssistantError(Exception):
    """Base class for every assistant error."""


class AssistantUnavailable(AssistantError):
    """The model API couldn't be reached, hit its rate limit or returned an error."""
