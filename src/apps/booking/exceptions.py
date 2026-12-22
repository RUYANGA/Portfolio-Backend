"""Errors raised inside booking. The API layer turns them into friendly messages."""


class BookingError(Exception):
    """Base class for every booking error."""


class CalendarUnavailable(BookingError):
    """A busy-time calendar could not be read and there is no recent copy."""


class CalendarFeedError(BookingError, ValueError):
    """A calendar feed URL or its content can't be used (wrong scheme, too large)."""


class VideoProviderError(BookingError, ValueError):
    """A video provider is configured with an unsafe URL or answered with something unusable."""
