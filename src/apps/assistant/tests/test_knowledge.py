"""The portfolio context given to the model: built from the database, cached, refreshed on edits."""

from apps.assistant.services.knowledge import build_context, portfolio_context
from apps.portfolio.models import Experience, Project
from apps.portfolio.tests.base import SEED_DATA, SeedTestCase, seed


class ContextTests(SeedTestCase):
    def test_context_covers_the_portfolio_from_the_database(self):
        seed()
        context = build_context()

        profile = SEED_DATA["profile"]
        self.assertIn(profile["name"], context)
        for job in SEED_DATA["experiences"]:
            self.assertIn(f"{job['role']} at {job['company']}", context)
        for project in Project.objects.all():
            self.assertIn(project.title, context)
            self.assertIn(f"/projects/{project.slug}", context)
        for lab in SEED_DATA["labs"]:
            self.assertIn(lab["title"], context)
        for cert in SEED_DATA["certifications"]:
            self.assertIn(cert["name"], context)
            self.assertIn(cert.get("description", ""), context)
        for section in ("## Skills", "## Education", "## Contact and booking", "/#contact", "/book"):
            self.assertIn(section, context)
        # Only the main address is given out, and the phone number comes with its rule.
        if profile.get("secondary_email"):
            self.assertNotIn(profile["secondary_email"], context)
        if profile.get("phone"):
            self.assertIn("share only if the visitor explicitly asks for a phone number", context)

    def test_context_is_cached_and_refreshed_after_an_edit(self):
        seed()
        first = portfolio_context()
        with self.assertNumQueries(0):
            self.assertEqual(portfolio_context(), first)

        job = Experience.objects.order_by("order", "id")[0]
        job.role = "Principal Kafka Wrangler"
        job.save()
        self.assertIn("Principal Kafka Wrangler", portfolio_context())

    def test_context_without_content_is_empty_not_an_error(self):
        self.assertNotIn("## Profile", build_context())
