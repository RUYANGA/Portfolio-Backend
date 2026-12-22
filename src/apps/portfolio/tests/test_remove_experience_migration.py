"""Migration 0019 removes only the AmaliTech "Backend Engineer" experience, and can be reversed."""

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

BEFORE = [("portfolio", "0018_rollback_content_model_cleanup")]
AFTER = [("portfolio", "0019_remove_amalitech_experience")]


class RemoveExperienceMigrationTests(TransactionTestCase):
    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_removes_only_that_entry_and_reverses(self):
        apps = self.migrate(BEFORE)
        Experience = apps.get_model("portfolio", "Experience")
        Experience.objects.all().delete()
        Experience.objects.create(role="Backend Engineer", company="AmaliTech", period="Sept 2025 – Aug 2026")
        Experience.objects.create(role="Apprentice", company="AmaliTech", period="2026")
        Experience.objects.create(role="Django Full-Stack Intern", company="VONSUNG", period="2026")

        Experience = self.migrate(AFTER).get_model("portfolio", "Experience")
        self.assertEqual(
            sorted(Experience.objects.values_list("company", "role")),
            [("AmaliTech", "Apprentice"), ("VONSUNG", "Django Full-Stack Intern")],
        )

        Experience = self.migrate(BEFORE).get_model("portfolio", "Experience")
        restored = Experience.objects.get(company="AmaliTech", role="Backend Engineer")
        self.assertEqual(restored.technologies, "Python, Apache Kafka, Redis, AWS, Docker")
