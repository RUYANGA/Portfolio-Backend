from datetime import datetime
from datetime import timezone as dt_timezone
from unittest import mock

from django.test import TestCase, override_settings

from apps.assistant.services.prompts import current_time, system_prompt


@override_settings(TIME_ZONE="Africa/Kigali")
class SystemPromptTests(TestCase):
    def test_current_time_is_local_and_names_the_zone(self):
        fixed = datetime(2026, 12, 21, 19, 55, tzinfo=dt_timezone.utc)
        with mock.patch("django.utils.timezone.now", return_value=fixed):
            self.assertEqual(current_time(), "Monday 21 December 2026, 21:55 (Africa/Kigali, UTC+02:00)")

    def test_prompt_includes_time_and_everyday_scope(self):
        prompt = system_prompt()
        self.assertIn("Local date and time for ", prompt)
        self.assertIn("Everyday questions", prompt)
        self.assertNotIn("{", prompt)
