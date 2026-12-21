from collections.abc import Iterable
from typing import Any

from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.renderers import BaseRenderer
from rest_framework.request import Request


class StreamFriendlyNegotiation(DefaultContentNegotiation):
    """
    Ignore the Accept header when picking a renderer.

    The chat client asks for `text/event-stream`. The stream itself is a StreamingHttpResponse that
    bypasses DRF's renderers, but DRF still checks Accept against them before the view runs and
    would answer 406 ("Could not satisfy the request Accept header"). Errors sent before the stream
    starts (400, 429, 503) are always JSON, which the client reads either way.
    """

    def select_renderer(
        self, request: Request, renderers: Iterable[BaseRenderer], format_suffix: str | None = None
    ) -> tuple[BaseRenderer, Any]:
        renderer = next(iter(renderers))
        return renderer, renderer.media_type
