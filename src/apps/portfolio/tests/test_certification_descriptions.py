"""Migration 0021: existing certificates get their description, dashboard edits are kept."""

from importlib import import_module

from django.apps import apps

from apps.portfolio.models import Certification

from .base import SEED_DATA, SeedTestCase, seed

migration = import_module("apps.portfolio.migrations.0021_fill_certification_descriptions")


class FillDescriptionsTests(SeedTestCase):
    def test_fills_empty_descriptions_with_the_seed_text_and_keeps_edits(self):
        seed()
        edited = "AI Literacy"
        Certification.objects.filter(name__in=migration.DESCRIPTIONS).update(description="")
        Certification.objects.filter(name=edited).update(description="My own words")

        migration.fill(apps, None)

        expected = {c["name"]: c["description"] for c in SEED_DATA["certifications"]} | {edited: "My own words"}
        self.assertEqual(dict(Certification.objects.values_list("name", "description")), expected)
