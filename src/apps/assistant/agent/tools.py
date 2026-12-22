"""
Tools the agent may call for facts that aren't in the portfolio content: the time anywhere, and
the next free slots on the booking page. Tools are read-only and return short plain text.
"""

from __future__ import annotations

from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from asgiref.sync import sync_to_async
from django.conf import settings
from django.utils import timezone
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool

from apps.assistant.services.visitor import valid_zone
from apps.booking.models import BookingSettings, MeetingType
from apps.booking.services.availability import available_slots

MAX_SLOTS = 6


def describe_time(zone_name: str = "") -> str:
    name = zone_name.strip() or settings.TIME_ZONE
    try:
        zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return f"Unknown time zone {name!r}. Use an IANA name such as Europe/London or America/New_York."
    now = timezone.now().astimezone(zone)
    offset = now.strftime("%z")
    return f"{now:%A} {now.day} {now:%B %Y, %H:%M} in {name} (UTC{offset[:3]}:{offset[3:]})"


@tool
async def current_time(time_zone: str = "") -> str:
    """Get the current date and time. Pass an IANA time zone such as "Europe/London" or
    "America/New_York" for a visitor's city; leave it empty for Merci's local time."""
    return describe_time(time_zone)


def describe_availability(days_ahead: int = 7, time_zone: str = "") -> str:
    config = BookingSettings.load()
    meeting = MeetingType.objects.filter(is_active=True).order_by("duration_minutes").first()
    if not config.is_enabled or meeting is None:
        return "Online booking is currently closed. Suggest the contact form (/#contact) instead."
    days = max(1, min(days_ahead, 14))
    now = timezone.now()
    slots = available_slots(meeting, now, now + timedelta(days=days), now=now, config=config)
    if not slots:
        return f"No free slots in the next {days} days. Suggest the contact form (/#contact)."
    zone_name = time_zone if valid_zone(time_zone) else config.timezone
    zone = ZoneInfo(zone_name)
    whose = "the visitor's" if zone_name == time_zone else "the portfolio owner's"
    shown = ", ".join(f"{s.astimezone(zone):%a %d %b %H:%M}" for s in slots[:MAX_SLOTS])
    more = f" (and {len(slots) - MAX_SLOTS} more)" if len(slots) > MAX_SLOTS else ""
    return (
        f"Next free {meeting.duration_minutes}-minute slots in {zone_name} time ({whose} time zone): "
        f"{shown}{more}. Visitors book and see the times in their own time zone at /book."
    )


@tool
async def booking_availability(days_ahead: int = 7, *, config: RunnableConfig) -> str:
    """Check Merci's real calendar for the next free call slots (up to 14 days ahead), shown in the
    visitor's time zone when known. Use it when a visitor asks when the portfolio owner is available, free or can meet.
    """
    visitor_zone = (config.get("configurable") or {}).get("time_zone", "")
    return await sync_to_async(describe_availability)(days_ahead, visitor_zone)


TOOLS: list[BaseTool] = [current_time, booking_availability]
