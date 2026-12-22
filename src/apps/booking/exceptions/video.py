"""Errors from video meeting providers."""

from .base import BookingError


class VideoProviderError(BookingError, ValueError):
    """A video provider is configured with an unsafe URL or answered with something unusable."""
