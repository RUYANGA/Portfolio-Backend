"""Errors raised inside analytics. The API layer turns them into plain HTTP responses."""


class AnalyticsError(Exception):
    """Base class for every analytics error."""


class InvalidHit(AnalyticsError):
    """A collected view or event the site's server sent with a missing or unknown value."""
