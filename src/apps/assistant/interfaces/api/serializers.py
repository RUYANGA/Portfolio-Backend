"""Validation of chat requests."""

from typing import Any

from django.conf import settings
from rest_framework import serializers

from apps.assistant.constants import INVALID_REQUEST
from apps.assistant.services.visitor import COUNTRY_CODE, PLACE, Visitor, valid_zone

MAX_CONVERSATION_MESSAGES = 100


class MessageSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=4000)


class VisitorSerializer(serializers.Serializer):
    """Optional and best effort: anything that doesn't look right is dropped, never an error."""

    time_zone = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")
    city = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")
    country = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")
    country_code = serializers.CharField(required=False, allow_blank=True, max_length=20, default="")

    def validate(self, attrs: dict[str, str]) -> Visitor:
        def place(value: str) -> str:
            value = value.strip()
            return value if len(value) <= 60 and PLACE.match(value) else ""

        zone = attrs["time_zone"].strip()
        code = attrs["country_code"].strip().upper()
        return Visitor(
            time_zone=zone if valid_zone(zone) else "",
            city=place(attrs["city"]),
            country=place(attrs["country"]),
            country_code=code if COUNTRY_CODE.match(code) and code not in ("XX", "T1") else "",
        )


class ChatRequestSerializer(serializers.Serializer):
    messages = MessageSerializer(many=True, allow_empty=False)
    session_id = serializers.RegexField(r"^[A-Za-z0-9_-]{0,64}$", required=False, allow_blank=True, default="")
    visitor = VisitorSerializer(required=False, default=Visitor)

    def validate_messages(self, value: list[dict[str, Any]]) -> list[dict[str, str]]:
        limit = settings.ASSISTANT_MAX_MESSAGE_CHARS
        if len(value) > MAX_CONVERSATION_MESSAGES:
            raise serializers.ValidationError("This conversation is too long. Start a new chat.")
        if value[-1]["role"] != "user":
            raise serializers.ValidationError("The last message must be a question.")
        if any(m["role"] == "user" and len(m["content"]) > limit for m in value):
            raise serializers.ValidationError(f"Please keep questions under {limit} characters.")
        # Only the most recent history is sent to the model, starting with a question.
        recent = value[-settings.ASSISTANT_MAX_HISTORY :]
        while recent[0]["role"] != "user":
            recent = recent[1:]
        return [{"role": m["role"], "content": m["content"]} for m in recent]


def first_error(errors: Any) -> str:
    """The first readable message in a (possibly nested) DRF error structure."""
    if isinstance(errors, dict):
        for value in errors.values():
            if found := first_error(value):
                return found
    elif isinstance(errors, list):
        for value in errors:
            if found := first_error(value):
                return found
    elif errors:
        return str(errors)
    return INVALID_REQUEST
