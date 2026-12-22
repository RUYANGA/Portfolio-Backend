"""A booked meeting."""

import secrets
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.db import models

from .meeting_type import MeetingType


def new_token() -> str:
    return secrets.token_urlsafe(24)


class Booking(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmed"
        CANCELLED = "cancelled", "Cancelled"

    meeting_type = models.ForeignKey(MeetingType, null=True, blank=True, on_delete=models.SET_NULL)
    # Kept on the booking so it reads the same if the meeting type is later edited or deleted.
    title = models.CharField(max_length=80)
    start = models.DateTimeField(db_index=True)
    end = models.DateTimeField()
    name = models.CharField(max_length=120)
    email = models.EmailField()
    company = models.CharField(max_length=120, blank=True)
    notes = models.TextField(max_length=2000, blank=True, help_text="What the visitor wants to discuss.")
    visitor_timezone = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CONFIRMED)
    # Calendar invitation identity: the same UID with a higher SEQUENCE updates or cancels the event.
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    sequence = models.PositiveIntegerField(default=0)
    cancel_token = models.CharField(max_length=64, default=new_token, unique=True, editable=False)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=300, blank=True)
    meeting_link = models.URLField(blank=True, help_text="Video call link for this booking.")
    meeting_provider = models.CharField(max_length=20, blank=True, help_text="Provider that created the video call.")
    reminders_sent = models.JSONField(
        default=list, blank=True, help_text="Reminder times (minutes before) already handled for this booking."
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start"]
        constraints = [
            models.CheckConstraint(condition=models.Q(end__gt=models.F("start")), name="booking_ends_after_start")
        ]

    @property
    def is_active(self) -> bool:
        return self.status == self.Status.CONFIRMED

    def __str__(self):
        return f"{self.title} with {self.name} at {self.start:%Y-%m-%d %H:%M} UTC"
