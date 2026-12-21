"""
POST /api/assistant/chat/: answers questions about the portfolio, streamed as Server-Sent Events.

Request:  {"messages": [{"role": "user" | "assistant", "content": "..."}], "session_id": "...",
           "visitor": {"time_zone": "Europe/London", "city": "London", "country": "United Kingdom",
                       "country_code": "GB"}}
          (visitor is optional: the time zone shapes the answer; city and country are also logged)
Response: text/event-stream, one JSON object per event:
    data: {"type": "delta", "text": "..."}       part of the answer
    data: {"type": "done"}                       the answer is complete
    data: {"type": "error", "message": "..."}    something failed; show the message
Errors before streaming starts are ordinary JSON responses: {"detail": "..."} with 400, 429 or 503.
"""

from typing import NoReturn

from django.http import HttpResponseBase, StreamingHttpResponse
from rest_framework import status
from rest_framework.exceptions import Throttled
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assistant.clients import llm
from apps.assistant.constants import OFFLINE
from apps.assistant.services.chat import answer_events
from apps.assistant.services.knowledge import portfolio_context
from apps.assistant.services.prompts import system_prompt

from .negotiation import StreamFriendlyNegotiation
from .serializers import ChatRequestSerializer, first_error
from .throttles import AssistantThrottle


class ChatView(APIView):
    authentication_classes: list = []  # public endpoint: no session, so no CSRF
    throttle_classes = [AssistantThrottle]
    throttle_scope = "assistant"
    content_negotiation_class = StreamFriendlyNegotiation  # the client sends Accept: text/event-stream

    def throttled(self, request: Request, wait: float | None) -> NoReturn:
        minutes = max(1, round((wait or 60) / 60))
        raise Throttled(
            wait,
            detail=(
                f"You've reached the question limit for now. Try again in about {minutes} minute"
                f"{'s' if minutes != 1 else ''}, or contact Merci directly through the contact form."
            ),
        )

    def post(self, request: Request) -> HttpResponseBase:
        if not llm.is_configured():
            return Response({"detail": OFFLINE}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        serializer = ChatRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"detail": first_error(serializer.errors)}, status=status.HTTP_400_BAD_REQUEST)
        visitor = serializer.validated_data["visitor"]
        stream = answer_events(
            system=system_prompt(visitor),
            context=portfolio_context(request),
            messages=serializer.validated_data["messages"],
            session_id=serializer.validated_data["session_id"],
            visitor=visitor,
        )
        response = StreamingHttpResponse(stream, content_type="text/event-stream; charset=utf-8")
        response["Cache-Control"] = "no-cache, no-store"
        response["X-Accel-Buffering"] = "no"  # tell Nginx-style proxies not to buffer the stream
        return response
