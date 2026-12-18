"""Facts about the running process, for the health and live-demo endpoints."""

import os
import time
from datetime import UTC, datetime

from django.conf import settings

# Set when the module is first imported, i.e. when the worker process loads Django.
STARTED_MONOTONIC = time.monotonic()
STARTED_AT = datetime.now(UTC).replace(microsecond=0)


def uptime_seconds() -> int:
    return int(time.monotonic() - STARTED_MONOTONIC)


def commit() -> str:
    """The commit the image was built from (APP_VERSION, set by CI), or "dev"."""
    return os.getenv("APP_VERSION", "dev")[:12]


def environment() -> str:
    """development / production / test, from the settings module in use."""
    return settings.SETTINGS_MODULE.rsplit(".", 1)[-1] if settings.SETTINGS_MODULE else "unknown"
