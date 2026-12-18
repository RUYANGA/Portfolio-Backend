"""
Request ID and timing for every response.

- X-Request-ID: taken from the proxy when it sends one (a short safe token), otherwise generated.
  Logged with each request (see apps.core.logging) so a user's report can be matched to the logs.
- Server-Timing / X-Response-Time: how long the API took, visible in the browser's network tab.
"""

from __future__ import annotations

import re
import time
import uuid
from contextvars import ContextVar

from django.http import HttpRequest, HttpResponse

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


def elapsed_ms(request: HttpRequest) -> float:
    start = getattr(request, "start_time", None)
    return round((time.perf_counter() - start) * 1000, 2) if start else 0.0


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request.start_time = time.perf_counter()  # type: ignore[attr-defined]
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex
        request.request_id = request_id  # type: ignore[attr-defined]
        token = request_id_var.set(request_id)
        try:
            response = self.get_response(request)
        finally:
            request_id_var.reset(token)
        duration = elapsed_ms(request)
        response["X-Request-ID"] = request_id
        response["X-Response-Time"] = f"{duration}ms"
        response["Server-Timing"] = f"app;dur={duration}"
        return response
