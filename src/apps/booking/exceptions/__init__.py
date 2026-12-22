"""
Errors raised inside booking. The API layer turns them into friendly messages.

Import them from here: from apps.booking.exceptions import …
"""

from .base import BookingError
from .calendar import CalendarFeedError, CalendarUnavailable
from .video import VideoProviderError

__all__ = ["BookingError", "CalendarUnavailable", "CalendarFeedError", "VideoProviderError"]
