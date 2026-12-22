"""
Errors raised inside analytics. The API layer turns them into plain HTTP responses.

Import them from here: from apps.analytics.exceptions import …
"""

from .base import AnalyticsError
from .collect import InvalidHit

__all__ = ["AnalyticsError", "InvalidHit"]
