from datetime import datetime
from datetime import timezone as dt_timezone
from unittest import mock

from django.test import TestCase, override_settings

from apps.assistant.services.prompts import current_time, listed, off_topic_reply, system_prompt
from apps.portfolio.models import Profile, Project


@override_settings(TIME_ZONE="Africa/Kigali")
class SystemPromptTests(TestCase):
    def test_current_time_is_local_and_names_the_zone(self):
        fixed = datetime(2026, 12, 21, 19, 55, tzinfo=dt_timezone.utc)
        with mock.patch("django.utils.timezone.now", return_value=fixed):
            self.assertEqual(current_time(), "Monday 21 December 2026, 21:55 (Africa/Kigali, UTC+02:00)")

    def test_prompt_includes_time_and_stays_on_topic(self):
        prompt = system_prompt()
        self.assertIn("Local date and time for ", prompt)
        self.assertIn("Staying on topic", prompt)
        self.assertIn("I can only answer questions related to", prompt)
        self.assertNotIn("{", prompt)

    def test_recruiter_rules_and_no_gendered_pronouns(self):
        Profile.objects.create(name="Merci Ruyanga", title="Backend Engineer", email="merci@example.com")
        prompt = system_prompt()
        self.assertIn('You are "Ask Merci"', prompt)
        self.assertIn("**Strong matches**", prompt)
        self.assertIn("**Worth verifying for a specific role**", prompt)
        self.assertIn("ask Merci directly at merci@example.com", prompt)
        self.assertIn("English, French or Kinyarwanda", prompt)
        rules = prompt.split("Never use gendered pronouns")[1]
        for pronoun in (" he ", " his ", " him ", " she ", " her "):
            self.assertNotIn(pronoun, rules.split("Staying on topic")[1])


class OffTopicReplyTests(TestCase):
    def test_names_the_owner_and_suggests_real_projects(self):
        profile = Profile.objects.create(name="Merci Ruyanga", title="Backend Engineer | Full-Stack Developer")
        for order, title in enumerate(["Old side project", "Agribridge", "INUMA", "Uni-Bridge"]):
            Project.objects.create(
                title=title, slug=title.lower().replace(" ", "-"), tagline="t", featured=order > 0, order=order
            )
        self.assertEqual(
            off_topic_reply(profile),
            "I can only answer questions related to Merci Ruyanga's engineering capabilities, "
            "projects, experience, education, certifications, and contact details.\n\n"
            "If you'd like to know more about Merci's work as a Backend Engineer or projects like "
            "Agribridge, INUMA, or Uni-Bridge, feel free to ask!",
        )

    def test_reads_well_without_projects_or_a_profile(self):
        reply = off_topic_reply(None)
        self.assertIn("work as a software engineer, feel free to ask!", reply)
        self.assertNotIn("projects like", reply)

    def test_lists_two_projects_with_or(self):
        self.assertEqual(listed(["A", "B"]), "A or B")
        self.assertEqual(listed(["A"]), "A")
