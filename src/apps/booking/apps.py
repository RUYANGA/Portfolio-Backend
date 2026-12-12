from django.apps import AppConfig


class BookingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.booking"
    label = "booking"
    verbose_name = "Meeting booking"

    def ready(self):
        from apps.caching import Tag, track

        from . import models

        track(models.BookingSettings, Tag.BOOKING)
        # Meeting types also appear in the public stats (portfolio tag).
        track(models.MeetingType, Tag.BOOKING, Tag.PORTFOLIO)
        # A new or cancelled booking changes the free slots; sending a reminder doesn't.
        track(models.Booking, Tag.BOOKING, ignore_fields={"reminders_sent"})
