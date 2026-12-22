"""Errors reading busy-time calendars."""

from .base import BookingError


class CalendarUnavailable(BookingError):
    """A busy-time calendar could not be read and there is no recent copy."""


class CalendarFeedError(BookingError, ValueError):
    """A calendar feed URL or its content can't be used (wrong scheme, too large)."""
