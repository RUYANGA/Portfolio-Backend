"""Errors while collecting views and events."""

from .base import AnalyticsError


class InvalidHit(AnalyticsError):
    """A collected view or event the site's server sent with a missing or unknown value."""
