"""Request and response shapes for the public booking API."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rest_framework import serializers

from apps.booking.models import MeetingType


class MeetingTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = MeetingType
        fields = ["slug", "title", "duration_minutes", "description"]


class BookingRequestSerializer(serializers.Serializer):
    type = serializers.SlugField()
    start = serializers.DateTimeField()
    name = serializers.CharField(max_length=120)
    email = serializers.EmailField()
    company = serializers.CharField(max_length=120, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=2000)
    timezone = serializers.CharField(max_length=64, required=False, allow_blank=True)
    # Honeypot: hidden from people, filled in by bots.
    website = serializers.CharField(required=False, allow_blank=True)

    def validate_type(self, value):
        meeting_type = MeetingType.objects.filter(slug=value, is_active=True).first()
        if meeting_type is None:
            raise serializers.ValidationError("Choose one of the meeting types.")
        return meeting_type

    def validate_name(self, value):
        if len(value.strip()) < 2:
            raise serializers.ValidationError("Enter your name.")
        return value.strip()

    def validate_notes(self, value):
        text = value.strip()
        if not text:
            raise serializers.ValidationError("Please tell me what you'd like to discuss.")
        return text

    def validate_timezone(self, value):
        try:
            return ZoneInfo(value).key if value else ""
        except (ZoneInfoNotFoundError, ValueError):
            return ""

    def validate(self, attrs):
        if attrs.pop("website", ""):
            raise serializers.ValidationError("Booking could not be made.")
        return attrs
