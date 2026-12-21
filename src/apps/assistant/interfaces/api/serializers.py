"""Validation of chat requests."""

from typing import Any

from django.conf import settings
from rest_framework import serializers

from apps.assistant.constants import INVALID_REQUEST

MAX_CONVERSATION_MESSAGES = 100


class MessageSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=4000)


class ChatRequestSerializer(serializers.Serializer):
    messages = MessageSerializer(many=True, allow_empty=False)
    session_id = serializers.RegexField(r"^[A-Za-z0-9_-]{0,64}$", required=False, allow_blank=True, default="")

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
