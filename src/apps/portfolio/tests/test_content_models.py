"""The content model: periods as dates, companies, achievements, skills, images and alt text."""

import io
import shutil
import tempfile
from datetime import date

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from PIL import Image

from apps.portfolio import periods
from apps.portfolio.images import optimise, slugify
from apps.portfolio.models import Certification, Company, Experience, Lab, Project, Skill, SkillGroup


def png(width=40, height=20, color="teal") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, "PNG")
    return buf.getvalue()


class PeriodTests(SimpleTestCase):
    def test_reads_the_formats_the_site_uses(self):
        cases = {
            "Sept 2025 – Present": (date(2025, 9, 1), "month", None),
            "2023 – Present": (date(2023, 1, 1), "year", None),
            "Mar 2025 – May 2025": (date(2025, 3, 1), "month", date(2025, 5, 1)),
            "Sept 2022 – 2023": (date(2022, 9, 1), "month", date(2023, 1, 1)),
            "September 2022 - June 2024": (date(2022, 9, 1), "month", date(2024, 6, 1)),
        }
        for text, (start, precision, end) in cases.items():
            with self.subTest(text):
                parsed = periods.parse_period(text)
                assert parsed is not None
                self.assertEqual((parsed.start, parsed.start_precision, parsed.end), (start, precision, end))

    def test_round_trip(self):
        for text in ["Sept 2025 – Present", "2023 – Present", "Mar 2025 – May 2025", "Sept 2022 – 2023"]:
            p = periods.parse_period(text)
            assert p is not None
            self.assertEqual(periods.format_period(p.start, p.start_precision, p.end, p.end_precision), text)

    def test_unreadable_text(self):
        for text in ["", "a while ago", "Smarch 2020 – 2021"]:
            self.assertIsNone(periods.parse_period(text))

    def test_whole_years(self):
        self.assertEqual(periods.whole_years_between(date(2022, 9, 1), date(2026, 8, 31)), 3)
        self.assertEqual(periods.whole_years_between(date(2022, 9, 1), date(2026, 9, 1)), 4)


class SlugTests(SimpleTestCase):
    def test_matches_the_sites_lab_links(self):
        # Same rule as the frontend's labSlug(): "&" reads as "and".
        self.assertEqual(slugify("GitOps Identity & Access Onboarding"), "gitops-identity-and-access-onboarding")
        self.assertEqual(slugify("Secure Multi-AZ Network"), "secure-multi-az-network")


class ImageTests(SimpleTestCase):
    def test_optimise_makes_webp_and_caps_size(self):
        data = optimise(png(3000, 1000))
        with Image.open(io.BytesIO(data)) as image:
            self.assertEqual(image.format, "WEBP")
            self.assertEqual(image.size, (2400, 800))


class ModelTests(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = self.settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        self.company = Company.named("AmaliTech")

    def job(self, **kwargs):
        values = {"role": "Engineer", "company": self.company, **kwargs}
        return Experience.objects.create(**values)

    def test_period_and_current_follow_the_dates(self):
        job = self.job(start_date=date(2026, 6, 1), end_date=date(2026, 12, 1))
        self.assertEqual(job.period, "Jun 2026 – Dec 2026")
        self.assertFalse(job.is_current)
        job.end_date = None
        job.save()
        self.assertEqual(job.period, "Jun 2026 – Present")
        self.assertTrue(job.is_current)

    def test_end_before_start_is_rejected_by_the_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.job(start_date=date(2026, 6, 1), end_date=date(2025, 1, 1))

    def test_company_lookup_is_case_insensitive(self):
        self.assertEqual(Company.named("amalitech"), self.company)
        self.assertEqual(self.company.slug, "amalitech")

    def test_highlights_keep_their_metrics(self):
        job = self.job(start_date=date(2026, 6, 1))
        job.set_highlights(["Cut latency", "Shipped API"])
        job.achievements.filter(text="Cut latency").update(metric="40% faster")
        job.set_highlights(["Shipped API", "Cut latency", "New line"])
        self.assertEqual(
            [(a.text, a.metric) for a in job.achievements.all()],
            [("Shipped API", ""), ("Cut latency", "40% faster"), ("New line", "")],
        )

    def test_skill_list_edits_keep_ratings(self):
        group = SkillGroup.objects.create(name="Backend")
        group.set_skills(["Python", "Django"])
        Skill.objects.filter(name="Django").update(proficiency="core", is_core=True)
        group.set_skills(["Django", "FastAPI", "django"])  # duplicates ignored, case-insensitively
        self.assertEqual(group.skill_list, ["Django", "FastAPI"])
        django = Skill.objects.get(name="Django")
        self.assertEqual((django.proficiency, django.is_core), ("core", True))

    def test_uploaded_images_are_optimised_named_and_described(self):
        cert = Certification(name="AWS Certified Cloud Practitioner", issuer="Amazon Web Services")
        cert.image = ContentFile(png(), name="IMG_2041 (1).PNG")
        cert.save()
        self.assertRegex(cert.image.name, r"^certificates/aws-certified-cloud-practitioner-[0-9a-f]{8}\.webp$")
        self.assertEqual(cert.image_alt, "AWS Certified Cloud Practitioner certificate issued by Amazon Web Services")
        self.assertEqual((cert.image_width, cert.image_height), (40, 20))

    def test_alt_text_given_is_kept(self):
        lab = Lab(title="VPC & Friends", category="Networking", summary="x", diagram_alt="Two subnets and an ALB")
        lab.diagram = ContentFile(png(), name="d.png")
        lab.save()
        self.assertEqual(lab.slug, "vpc-and-friends")
        self.assertEqual(lab.diagram_alt, "Two subnets and an ALB")
        self.assertTrue(lab.diagram.name.startswith("labs/vpc-and-friends-"))

    def test_database_refuses_an_image_without_alt_text(self):
        project = Project(title="X", slug="x", tagline="t", description="d")
        project.cover_image = ContentFile(png(), name="c.png")
        project.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Project.objects.filter(pk=project.pk).update(cover_image_alt="")

    def test_a_missing_file_does_not_break_loading(self):
        cert = Certification(name="Lost")
        cert.image = ContentFile(png(), name="x.png")
        cert.save()
        Certification.objects.filter(pk=cert.pk).update(image_width=None, image_height=None)
        cert.image.storage.delete(cert.image.name)
        loaded = Certification.objects.get(pk=cert.pk)  # used to raise FileNotFoundError
        self.assertIsNone(loaded.image_width)


class AdminCompatibilityTests(TestCase):
    """The dashboard in production sends the old shapes; they must keep working."""

    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = self.settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        get_user_model().objects.create_superuser("owner", "o@example.com", "owner-pass-123")
        token = self.client.post(
            "/api/admin/auth/login/",
            {"username": "owner", "password": "owner-pass-123"},
            content_type="application/json",
        ).json()["token"]
        self.token = f"Token {token}"

    def post(self, path, data):
        return self.client.post(
            f"/api/admin/{path}", data, content_type="application/json", HTTP_AUTHORIZATION=self.token
        )

    def test_old_experience_payload(self):
        res = self.post(
            "experiences/",
            {
                "role": "Backend Engineer",
                "company": "Binary Hub",
                "period": "2023 – Present",
                "is_current": True,
                "highlights": ["Built APIs"],
                "technologies": ["NestJS"],
            },
        )
        self.assertEqual(res.status_code, 201, res.content)
        data = res.json()
        self.assertEqual(data["company"], "Binary Hub")
        self.assertEqual((data["start_date"], data["end_date"], data["is_current"]), ("2023-01-01", None, True))
        self.assertEqual(data["highlights"], ["Built APIs"])
        # A second role at the same company groups under it.
        self.post("experiences/", {"role": "Lead", "company": "binary hub", "start_date": "2025-01-01"})
        self.assertEqual(Company.objects.get(name="Binary Hub").roles.count(), 2)

    def test_new_experience_payload(self):
        res = self.post(
            "experiences/",
            {
                "role": "Apprentice",
                "company": "AmaliTech",
                "employment_type": "apprenticeship",
                "start_date": "2026-06-01",
                "end_date": "2026-12-01",
                "achievements": [{"text": "Built a FastAPI service", "metric": "p95 120 ms"}],
            },
        )
        self.assertEqual(res.status_code, 201, res.content)
        data = res.json()
        self.assertEqual(data["period"], "Jun 2026 – Dec 2026")
        self.assertEqual(data["achievements"], [{"text": "Built a FastAPI service", "metric": "p95 120 ms"}])
        bad = self.post(
            "experiences/",
            {"role": "X", "company": "Y", "start_date": "2026-06-01", "end_date": "2026-01-01"},
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIn("end_date", bad.json())

    def test_skill_group_payload(self):
        res = self.post("skill-groups/", {"name": "Data", "skills": ["PostgreSQL", "Redis"]})
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["skills"], ["PostgreSQL", "Redis"])
        skill = Skill.objects.get(name="Redis")
        res = self.client.patch(
            f"/api/admin/skills/{skill.pk}/",
            {"proficiency": "proficient", "is_core": True},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.token,
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["category"], "Data")

    def test_testimonial_upload(self):
        res = self.client.post(
            "/api/admin/testimonials/",
            {
                "name": "Jane Doe",
                "title": "Engineering Manager",
                "quote": "A pleasure to work with.",
                "photo": SimpleUploadedFile("jane.png", png(), content_type="image/png"),
            },
            HTTP_AUTHORIZATION=self.token,
        )
        self.assertEqual(res.status_code, 201, res.content)
        data = res.json()
        self.assertEqual(data["photo_alt"], "Photo of Jane Doe")
        self.assertFalse(data["is_published"])
        self.assertRegex(data["photo"], r"/media/testimonials/jane-doe-[0-9a-f]{8}\.webp$")
