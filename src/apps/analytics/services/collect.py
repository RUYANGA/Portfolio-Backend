"""
Cleaning what the site's server sends to /api/analytics/collect/: bots, paths with private tokens,
referrers, devices and a daily visitor hash that can't be traced back to a person.
"""

import hashlib
import re
from datetime import date
from typing import Any
from urllib.parse import urlparse

from django.conf import settings

from apps.analytics.exceptions import InvalidHit

MAX_DURATION = 30 * 60  # a tab left open overnight shouldn't count as hours of reading
EVENTS = {"cv_download", "booking", "contact", "project_open", "lab_open", "share", "outbound", "section"}

BOT = re.compile(
    r"bot|crawl|spider|slurp|preview|facebookexternalhit|headless|lighthouse|pingdom|uptime|monitor|"
    r"curl|wget|python-requests|httpx|axios|go-http|java/|okhttp|scrapy|vercel-screenshot",
    re.I,
)
# Paths that carry a private token are counted without it.
PRIVATE_PATHS = [(re.compile(r"^/book/manage/[^/]+"), "/book/manage")]


def parse_user_agent(ua: str) -> tuple[str, str, str]:
    """(device, browser, os) from a User-Agent string, good enough for a dashboard."""
    if re.search(r"iPad|Tablet", ua) or ("Android" in ua and "Mobile" not in ua):
        device = "Tablet"
    elif re.search(r"Mobi|iPhone|iPod|Android", ua):
        device = "Mobile"
    else:
        device = "Desktop"

    browsers = [
        (r"Edg(e|A|iOS)?/", "Edge"),
        (r"OPR/|Opera", "Opera"),
        (r"SamsungBrowser", "Samsung Internet"),
        (r"Firefox|FxiOS", "Firefox"),
        (r"Chrome|CriOS", "Chrome"),
        (r"Version/[\d.]+.*Safari", "Safari"),
    ]
    browser = next((name for pattern, name in browsers if re.search(pattern, ua)), "Other")

    systems = [
        (r"iPhone|iPad|iPod", "iOS"),
        (r"Android", "Android"),
        (r"Windows", "Windows"),
        (r"CrOS", "ChromeOS"),
        (r"Mac OS X|Macintosh", "macOS"),
        (r"Linux", "Linux"),
    ]
    os_name = next((name for pattern, name in systems if re.search(pattern, ua)), "Other")
    return device, browser, os_name


def clean_path(value: Any) -> str:
    path = str(value or "/").split("?")[0].split("#")[0][:200] or "/"
    if not path.startswith("/"):
        path = "/" + path
    for pattern, replacement in PRIVATE_PATHS:
        path = pattern.sub(replacement, path)
    return path


def referrer_host(value: Any) -> str:
    host = (urlparse(str(value or "")).hostname or "").lower().removeprefix("www.")
    own = (urlparse(settings.SITE_URL).hostname or "").lower().removeprefix("www.")
    return "" if not host or host == own else host[:120]


def visitor_hash(ip: str, ua: str, day: date) -> str:
    """Same person + browser on the same day gives the same value; nothing more can be learned from it."""
    raw = f"{settings.SECRET_KEY}:{day.isoformat()}:{ip}:{ua}".encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def check_kind(kind: str, name: Any) -> None:
    """A view, or one of the known events; anything else is refused."""
    if kind == "event" and name not in EVENTS:
        raise InvalidHit("Unknown event.")
    if kind not in ("view", "event"):
        raise InvalidHit("Unknown type.")
