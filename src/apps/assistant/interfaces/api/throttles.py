from django.conf import settings
from rest_framework.throttling import ScopedRateThrottle


class AssistantThrottle(ScopedRateThrottle):
    """Per-IP limit on questions, read from ASSISTANT_RATE_LIMIT (e.g. 20/hour) on every request."""

    def get_rate(self) -> str:
        return str(settings.ASSISTANT_RATE_LIMIT)
