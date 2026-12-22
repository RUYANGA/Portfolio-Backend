"""Booking lifecycle: sending the invitations and cancelling."""

import logging

from django.utils import timezone

from apps.booking.models import Booking
from apps.booking.services.invites import booking_emails

logger = logging.getLogger(__name__)


def send_booking_emails(booking: Booking, cancel: bool = False, cancelled_by: str = "") -> None:
    """Send the invitations; the booking is already saved, so a mail failure is only logged."""
    for message in booking_emails(booking, cancel=cancel, cancelled_by=cancelled_by):
        try:
            message.send()
        except Exception:  # noqa: BLE001
            logger.exception("Booking email to %s failed", ", ".join(message.to))


def cancel_booking(booking: Booking, reason: str = "", cancelled_by: str = "") -> None:
    booking.status = Booking.Status.CANCELLED
    booking.cancelled_at = timezone.now()
    booking.cancel_reason = reason.strip()
    booking.sequence += 1
    booking.save(update_fields=["status", "cancelled_at", "cancel_reason", "sequence"])
    send_booking_emails(booking, cancel=True, cancelled_by=cancelled_by)
