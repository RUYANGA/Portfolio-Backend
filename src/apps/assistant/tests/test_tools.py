"""The agent's tools: the time in any zone, and the next free booking slots."""

from datetime import UTC, datetime
from unittest import mock

from django.test import TestCase, override_settings

from apps.assistant.agent import tools
from apps.booking.models import BookingSettings, MeetingType

NOW = datetime(2026, 12, 21, 19, 55, tzinfo=UTC)


@override_settings(TIME_ZONE="Africa/Kigali")
class CurrentTimeTests(TestCase):
    def test_site_time_by_default_and_any_zone_on_request(self):
        with mock.patch("django.utils.timezone.now", return_value=NOW):
            self.assertEqual(tools.describe_time(), "Monday 21 December 2026, 21:55 in Africa/Kigali (UTC+02:00)")
            self.assertEqual(
                tools.describe_time("America/New_York"),
                "Monday 21 December 2026, 14:55 in America/New_York (UTC-05:00)",
            )

    def test_unknown_zone_is_explained(self):
        self.assertIn("Unknown time zone", tools.describe_time("Mars/Olympus"))
        self.assertIn("Unknown time zone", tools.describe_time("../etc"))


class BookingAvailabilityTests(TestCase):
    def setUp(self):
        MeetingType.objects.all().delete()
        self.config = BookingSettings.load()

    def test_closed_when_booking_is_off_or_has_no_meeting_types(self):
        self.assertIn("closed", tools.describe_availability())
        MeetingType.objects.create(title="Intro", slug="intro", duration_minutes=30)
        self.config.is_enabled = False
        self.config.save()
        self.assertIn("closed", tools.describe_availability())

    def test_lists_the_next_slots_in_the_owner_time_zone(self):
        MeetingType.objects.create(title="Intro", slug="intro", duration_minutes=30)
        slots = [datetime(2026, 12, 22, 7 + i, 0, tzinfo=UTC) for i in range(8)]
        with mock.patch.object(tools, "available_slots", return_value=slots) as found:
            text = tools.describe_availability(days_ahead=60)
        self.assertIn("30-minute slots in Africa/Kigali time (the portfolio owner's time zone): Tue 22 Dec 09:00", text)
        self.assertIn("(and 2 more)", text)
        self.assertIn("/book", text)
        start, end = found.call_args.args[1:3]
        self.assertEqual((end - start).days, 14)  # capped

    def test_slots_in_the_visitor_time_zone(self):
        MeetingType.objects.create(title="Intro", slug="intro", duration_minutes=30)
        slots = [datetime(2026, 12, 22, 9, 0, tzinfo=UTC)]
        with mock.patch.object(tools, "available_slots", return_value=slots):
            text = tools.describe_availability(time_zone="America/New_York")
            fallback = tools.describe_availability(time_zone="Bad/Zone")
        self.assertIn("in America/New_York time (the visitor's time zone): Tue 22 Dec 04:00", text)
        self.assertIn("in Africa/Kigali time (the portfolio owner's time zone): Tue 22 Dec 11:00", fallback)

    def test_no_free_slots(self):
        MeetingType.objects.create(title="Intro", slug="intro", duration_minutes=30)
        with mock.patch.object(tools, "available_slots", return_value=[]):
            self.assertIn("No free slots in the next 7 days", tools.describe_availability())
