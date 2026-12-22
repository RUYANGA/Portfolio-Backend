"""Your availability rules and where invitations go (a single record), with their validators."""

import secrets
import uuid
from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.db import models

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def default_weekly_hours():
    """Weekdays 09:00 to 17:00 with a lunch break; weekends off."""
    workday = [["09:00", "12:30"], ["13:30", "17:00"]]
    return {day: (workday if day not in ("sat", "sun") else []) for day in WEEKDAYS}


# How long before a meeting reminders go out (minutes): a day before and an hour before.
DEFAULT_REMINDERS = [1440, 60]
MAX_REMINDER_MINUTES = 7 * 24 * 60


def default_reminders():
    return list(DEFAULT_REMINDERS)


def validate_reminders(value) -> None:
    if not isinstance(value, list) or len(value) > 5:
        raise ValidationError("Choose up to five reminder times.")
    for minutes in value:
        if not isinstance(minutes, int) or isinstance(minutes, bool) or not 5 <= minutes <= MAX_REMINDER_MINUTES:
            raise ValidationError("Each reminder must be between 5 minutes and 7 days before the meeting.")
    if len(set(value)) != len(value):
        raise ValidationError("Each reminder time can only be chosen once.")


def parse_hhmm(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def split_emails(value: str) -> list[str]:
    return [item.strip() for item in (value or "").replace(",", "\n").splitlines() if item.strip()]


class BookingSettings(models.Model):
    """Single record: when you can be booked and where invitations go."""

    is_enabled = models.BooleanField(default=True, help_text="Turn off to hide the booking page.")
    timezone = models.CharField(max_length=64, default="Africa/Kigali", help_text="Your time zone (IANA name).")
    weekly_hours = models.JSONField(
        default=default_weekly_hours,
        help_text='Bookable hours per weekday, e.g. {"mon": [["09:00", "17:00"]], "sat": []}.',
    )
    min_notice_hours = models.PositiveSmallIntegerField(default=12, help_text="How soon a meeting can start.")
    max_days_ahead = models.PositiveSmallIntegerField(default=30, help_text="How far ahead visitors can book.")
    buffer_minutes = models.PositiveSmallIntegerField(default=15, help_text="Free time kept around every meeting.")
    slot_step_minutes = models.PositiveSmallIntegerField(
        default=30, help_text="Start times are offered every N minutes."
    )
    daily_limit = models.PositiveSmallIntegerField(default=4, help_text="Most bookings in one day (0 = no limit).")
    calendar_emails = models.TextField(
        blank=True,
        help_text="Every address that should receive the calendar invitation, one per line "
        "(e.g. your Gmail and your Outlook work address).",
    )
    meeting_link = models.URLField(blank=True, help_text="Default video call link added to every invitation.")
    video_provider = models.CharField(
        max_length=20,
        choices=[("manual", "Manual link"), ("google_meet", "Google Meet"), ("microsoft_teams", "Microsoft Teams")],
        default="manual",
        help_text="How video calls are created for bookings.",
    )
    reminder_minutes = models.JSONField(
        default=default_reminders,
        blank=True,
        validators=[validate_reminders],
        help_text="Minutes before each meeting when reminders go out, e.g. [1440, 60]. Empty = none.",
    )
    remind_guest = models.BooleanField(default=True, help_text="Send the guest a reminder too.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "booking settings"
        verbose_name_plural = "booking settings"

    @classmethod
    def load(cls) -> "BookingSettings":
        obj = cls.objects.first()
        return obj if obj is not None else cls.objects.create()

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def calendar_email_list(self) -> list[str]:
        return split_emails(self.calendar_emails)

    def clean(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValidationError({"timezone": "Unknown time zone. Use a name like Africa/Kigali."})
        validate_weekly_hours(self.weekly_hours)
        if self.slot_step_minutes < 5:
            raise ValidationError({"slot_step_minutes": "Use at least 5 minutes."})

    def __str__(self):
        return "Booking settings"


def validate_weekly_hours(value) -> None:
    if not isinstance(value, dict) or set(value) - set(WEEKDAYS):
        raise ValidationError({"weekly_hours": f"Use the weekdays {', '.join(WEEKDAYS)} as keys."})
    for day, ranges in value.items():
        if not isinstance(ranges, list):
            raise ValidationError({"weekly_hours": f"{day}: expected a list of [start, end] pairs."})
        previous_end = None
        for pair in ranges:
            try:
                start, end = (parse_hhmm(v) for v in pair)
            except (TypeError, ValueError):
                raise ValidationError({"weekly_hours": f"{day}: times must look like 09:00."})
            if start >= end:
                raise ValidationError({"weekly_hours": f"{day}: each range must end after it starts."})
            if previous_end and start < previous_end:
                raise ValidationError({"weekly_hours": f"{day}: ranges must be in order and not overlap."})
            previous_end = end
