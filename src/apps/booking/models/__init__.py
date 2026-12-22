"""
Meeting booking: your availability rules, the meeting types visitors choose from, and bookings.

Old migrations refer to the helpers here as apps.booking.models.<name>, so they stay importable.
"""

from .booking import Booking, new_token
from .booking_settings import (
    DEFAULT_REMINDERS,
    MAX_REMINDER_MINUTES,
    WEEKDAYS,
    BookingSettings,
    default_reminders,
    default_weekly_hours,
    parse_hhmm,
    split_emails,
    validate_reminders,
    validate_weekly_hours,
)
from .meeting_type import MeetingType

__all__ = [
    "DEFAULT_REMINDERS",
    "MAX_REMINDER_MINUTES",
    "WEEKDAYS",
    "Booking",
    "BookingSettings",
    "MeetingType",
    "default_reminders",
    "default_weekly_hours",
    "new_token",
    "parse_hhmm",
    "split_emails",
    "validate_reminders",
    "validate_weekly_hours",
]
