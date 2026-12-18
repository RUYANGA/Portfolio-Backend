"""
Migrations 0016-0018 roll back the content model upgrade (0013-0015) without losing content.

The test database is moved back to 0015, filled the way the upgrade stored content, then migrated
forward through the rollback; the original columns must hold the same content again.
"""

from datetime import date

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

UPGRADED = [("portfolio", "0015_content_model_cleanup")]
ROLLED_BACK = [("portfolio", "0018_rollback_content_model_cleanup")]


class RollbackMigrationTests(TransactionTestCase):
    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def tearDown(self):
        # Leave the schema at the latest migration for the tests that follow.
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_content_comes_back_into_the_original_columns(self):
        apps = self.migrate(UPGRADED)
        Company = apps.get_model("portfolio", "Company")
        Experience = apps.get_model("portfolio", "Experience")
        Achievement = apps.get_model("portfolio", "Achievement")
        SkillGroup = apps.get_model("portfolio", "SkillGroup")
        Skill = apps.get_model("portfolio", "Skill")
        Resume = apps.get_model("portfolio", "Resume")
        Certification = apps.get_model("portfolio", "Certification")

        hub = Company.objects.create(name="UR Binary Hub", slug="ur-binary-hub")
        amalitech = Company.objects.create(name="AmaliTech", slug="amalitech")
        job = Experience.objects.create(
            role="Backend Engineer", company=hub, period="2023 – Present", start_date=date(2023, 1, 1), order=0
        )
        Achievement.objects.create(experience=job, text="Second", order=1)
        Achievement.objects.create(experience=job, text="First", order=0, metric="40% faster")
        Experience.objects.create(
            role="Backend & AI Engineering Apprentice",
            company=amalitech,
            period="Jun 2026 – Dec 2026",
            employment_type="apprenticeship",
            order=1,
        )
        edited = Experience.objects.create(
            role="Backend & AI Engineering Apprentice", company=amalitech, period="Jun 2026 – Present", order=2
        )
        group = SkillGroup.objects.create(name="Backend", order=0)
        Skill.objects.create(group=group, name="Django", order=1)
        Skill.objects.create(group=group, name="Python", order=0)
        Resume.objects.create(
            content={
                "experience": [
                    {
                        "role": "Backend & AI Engineering Apprentice",
                        "company": "AmaliTech",
                        "period": "Jun 2026 – Dec 2026",
                    }
                ]
            }
        )
        long_name = "certificates/" + "a" * 120 + "-1a2b3c4d.webp"
        cert = Certification.objects.create(name="AWS", order=0)
        # Set without loading the record: there's no file, and loading would try to measure it.
        Certification.objects.filter(pk=cert.pk).update(image=long_name, image_alt="AWS certificate")

        apps = self.migrate(ROLLED_BACK)
        Experience = apps.get_model("portfolio", "Experience")
        SkillGroup = apps.get_model("portfolio", "SkillGroup")
        Resume = apps.get_model("portfolio", "Resume")
        Certification = apps.get_model("portfolio", "Certification")

        hub_job = Experience.objects.get(pk=job.pk)
        self.assertEqual((hub_job.company, hub_job.highlights), ("UR Binary Hub", "First\nSecond"))
        restored = Experience.objects.get(order=1)
        self.assertEqual(
            (restored.company, restored.role, restored.period),
            ("AmaliTech", "Backend Engineer", "Sept 2025 – Aug 2026"),
        )
        self.assertTrue(restored.highlights.startswith("Designed and built AI-powered backend microservices"))
        # Edited after the upgrade: left as it is.
        self.assertEqual(Experience.objects.get(pk=edited.pk).role, "Backend & AI Engineering Apprentice")
        self.assertEqual(SkillGroup.objects.get(pk=group.pk).skills, "Python, Django")
        draft = Resume.objects.get().content["experience"][0]
        self.assertEqual((draft["role"], draft["period"]), ("Backend Engineer", "Sept 2025 – Aug 2026"))
        self.assertEqual(len(draft["bullets"]), 5)
        name = Certification.objects.filter(pk=cert.pk).values_list("image", flat=True).get()
        self.assertTrue(name.startswith("certificates/aaa"))
        self.assertLessEqual(len(name), 100)
        self.assertNotIn("portfolio_company", connection.introspection.table_names())
