"""
One error format for API v1:

    {"error": {"code": "not_found", "message": "Project not found.", "details": {}}}

`code` is stable and machine-readable, `message` is for people, and `details` holds per-field
validation messages ({"email": ["Enter a valid email address."]}) or other context
(e.g. {"retry_after": 120} when rate limited).

Only /api/v1/ uses it. The original /api/ endpoints and the dashboard API keep DRF's default
format, which the current site and dashboard read.
"""

from __future__ import annotations

from typing import Any

from django.http import Http404, HttpRequest, JsonResponse
from rest_framework import exceptions, serializers
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

V1_PREFIX = "/api/v1/"

STATUS_CODES = {
    400: "invalid",
    401: "not_authenticated",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    415: "unsupported_media_type",
    429: "throttled",
    500: "server_error",
    503: "service_unavailable",
}


def error_body(code: str, message: str, details: Any = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def _first_message(detail: Any) -> str:
    if isinstance(detail, dict):
        for value in detail.values():
            return _first_message(value)
        return ""
    if isinstance(detail, list):
        return _first_message(detail[0]) if detail else ""
    return str(detail)


def _code(exc: Exception, status_code: int) -> str:
    if isinstance(exc, exceptions.ValidationError):
        return "validation_error"
    if isinstance(exc, Http404):
        return "not_found"
    if isinstance(exc, exceptions.APIException):
        codes = exc.get_codes()
        if isinstance(codes, str):
            return codes
    return STATUS_CODES.get(status_code, "error")


def exception_handler(exc: Exception, context: dict) -> Response | None:
    response = drf_exception_handler(exc, context)
    request = context.get("request")
    if response is None or request is None or not request.path.startswith(V1_PREFIX):
        return response

    detail = response.data
    code = _code(exc, response.status_code)
    if isinstance(exc, exceptions.ValidationError):
        details = detail if isinstance(detail, dict) else {"non_field_errors": detail}
        details = {k: v for k, v in details.items() if k != "detail"} or details
        message = "Some fields need attention." if len(details) > 1 else _first_message(detail)
    elif isinstance(exc, exceptions.Throttled):
        wait = getattr(exc, "wait", None)  # set by DRF at runtime; missing from its type stubs
        details = {"retry_after": int(wait) if wait is not None else None}
        message = "Too many requests. Try again later."
    else:
        details = {}
        message = _first_message(detail) or "Something went wrong."
    response.data = error_body(code, message, details)
    return response


def json_not_found(request: HttpRequest, *args, **kwargs) -> JsonResponse:
    """For URLs under /api/v1/ that match no endpoint."""
    return JsonResponse(error_body("not_found", "There's no endpoint at this address."), status=404)


def json_server_error(request: HttpRequest) -> JsonResponse:
    return JsonResponse(error_body("server_error", "Something went wrong on our side."), status=500)


class ErrorDetailSerializer(serializers.Serializer):
    code = serializers.CharField(help_text="Stable, machine-readable code, e.g. validation_error, not_found.")
    message = serializers.CharField(help_text="Human-readable summary.")
    details = serializers.DictField(help_text="Per-field messages, or extra context such as retry_after.")


class ErrorSerializer(serializers.Serializer):
    """The body of every v1 error response (documentation only)."""

    error = ErrorDetailSerializer()
