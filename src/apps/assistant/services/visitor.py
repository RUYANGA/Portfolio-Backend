"""
Where the visitor is, so answers about dates and times use their local time.

The chat widget sends the browser's time zone (e.g. "Europe/London") and the country and city the
site's host derives from the connection. The city and country are saved with the chat log so the
owner can see where questions come from; the IP address is never seen here. Location names are
short, letters only, and treated as data in the prompt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.utils import timezone

# Up to four words of letters, e.g. "Kigali", "New York", "Côte d'Ivoire", "Bosnia and Herzegovina".
COUNTRY_CODE = re.compile(r"^[A-Z]{2}$")
PLACE = re.compile(r"^[^\W\d_]+(?:[ '’.-][^\W\d_]+){0,3}\.?$")


def valid_zone(name: str) -> bool:
    if not name or len(name) > 64 or ".." in name:
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def format_time(zone_name: str) -> str:
    """e.g. "Monday 21 December 2026, 21:55 (UTC+02:00)"."""
    now = timezone.now().astimezone(ZoneInfo(zone_name))
    offset = now.strftime("%z")
    return f"{now:%A} {now.day} {now:%B %Y, %H:%M} (UTC{offset[:3]}:{offset[3:]})"


@dataclass(frozen=True)
class Visitor:
    time_zone: str = ""
    city: str = ""
    country: str = ""
    country_code: str = ""

    @property
    def place(self) -> str:
        return ", ".join(p for p in (self.city, self.country) if p)

    def describe(self) -> str:
        """One or two sentences for the system prompt."""
        if not self.time_zone and not self.place:
            return (
                "The visitor's location and time zone are unknown: if they ask about times or dates, "
                "give the site owner's time with its time zone, or ask where they are."
            )
        parts = []
        if self.place:
            parts.append(f'The visitor appears to be in "{self.place}" (from their connection; may be approximate).')
        if self.time_zone:
            parts.append(
                f"Their time zone is {self.time_zone}, where it is now {format_time(self.time_zone)}. "
                "Use the visitor's local date and time when they ask about dates or times, and name the time zone."
            )
        return " ".join(parts)
