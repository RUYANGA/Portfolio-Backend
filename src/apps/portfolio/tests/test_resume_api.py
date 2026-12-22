"""Dashboard CV builder: draft, preview, publish (the site's CV changes), versions and restore."""

import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.portfolio.models import Profile, Resume, ResumeVersion
from apps.portfolio.services.resume_content import first_draft


class ResumeApiTests(TestCase):
    def setUp(self):
        # A media folder per test, so every test's version 1 gets the clean cv/v1/ path.
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        overridden = self.settings(MEDIA_ROOT=media)
        overridden.enable()
        self.addCleanup(overridden.disable)
        get_user_model().objects.create_superuser("owner", "o@example.com", "owner-pass-123")
        res = self.client.post(
            "/api/admin/auth/login/",
            {"username": "owner", "password": "owner-pass-123"},
            content_type="application/json",
        )
        self.token = f"Token {res.json()['token']}"
        if not Profile.objects.exists():
            Profile.objects.create(
                name="Merci Ruyanga", title="Backend Engineer", headline="x", summary="y", email="m@x.co"
            )

    def api(self, method, path, data=None):
        return getattr(self.client, method)(
            f"/api/admin/resume/{path}", data, content_type="application/json", HTTP_AUTHORIZATION=self.token
        )

    def content(self, **changes):
        return {**first_draft(), **changes}

    def test_requires_staff(self):
        self.assertEqual(self.client.get("/api/admin/resume/").status_code, 401)

    def test_first_draft_is_the_current_cv(self):
        data = self.api("get", "").json()
        self.assertEqual(data["content"]["basics"]["name"], "Merci Ruyanga")
        self.assertTrue(data["content"]["competencies"])  # from seed/resume.json
        self.assertTrue(data["unpublished"])
        self.assertEqual(data["versions"], [])

    def test_save_draft_validates(self):
        res = self.api("put", "", {"content": self.content(summary="New summary")})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Resume.objects.get().content["summary"], "New summary")
        bad = self.api("put", "", {"content": self.content(basics={"name": ""})})
        self.assertEqual(bad.status_code, 400)
        self.assertIn("name is required", bad.json()["detail"])
        too_long = self.api("put", "", {"content": self.content(summary="x" * 3000)})
        self.assertEqual(too_long.status_code, 400)

    def test_preview_returns_a_pdf(self):
        res = self.api("post", "preview/", {"content": self.content()})
        self.assertEqual(res["Content-Type"], "application/pdf")
        self.assertTrue(res.content.startswith(b"%PDF"))

    def test_publish_makes_it_the_sites_cv_and_keeps_versions(self):
        first = self.api("post", "publish/", {"content": self.content(), "note": "First"})
        self.assertEqual(first.status_code, 201)
        profile = Profile.objects.get()
        self.assertEqual(profile.cv_file.name, "cv/v1/Merci_Ruyanga_CV.pdf")
        self.assertTrue(profile.cv_file.read().startswith(b"%PDF"))
        data = first.json()
        self.assertEqual(data["live"], {"source": "builder", "version": 1, "url": data["live"]["url"]})
        self.assertFalse(data["unpublished"])

        second = self.api("post", "publish/", {"content": self.content(summary="Updated")}).json()
        self.assertEqual([v["number"] for v in second["versions"]], [2, 1])
        self.assertEqual(Profile.objects.get().cv_file.name, "cv/v2/Merci_Ruyanga_CV.pdf")
        self.assertTrue(second["versions"][0]["live"])

        # The public API serves the new CV.
        public = self.client.get("/api/portfolio/").json()["profile"]["cv_file"]
        self.assertTrue(public.endswith("/cv/v2/Merci_Ruyanga_CV.pdf"))

    def test_restore_loads_a_version_into_the_draft(self):
        self.api("post", "publish/", {"content": self.content(summary="Version one")})
        self.api("post", "publish/", {"content": self.content(summary="Version two")})
        data = self.api("post", "versions/1/restore/").json()
        self.assertEqual(data["content"]["summary"], "Version one")
        self.assertTrue(data["unpublished"])
        self.assertEqual(ResumeVersion.objects.count(), 2)  # restoring doesn't publish
        self.assertEqual(self.api("post", "versions/99/restore/").status_code, 404)

    def test_file_outside_the_history_is_reported(self):
        profile = Profile.objects.get()
        profile.cv_file.name = "cv/Merci_Ruyanga_CV.pdf"
        profile.save()
        live = self.api("get", "").json()["live"]
        self.assertEqual((live["source"], live["version"]), ("file", None))

    # ---------- Uploading a PDF from the computer ----------

    def upload(self, data=b"%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", name="My CV (final).pdf", **extra):
        return self.client.post(
            "/api/admin/resume/upload/",
            {"file": SimpleUploadedFile(name, data, content_type="application/pdf"), **extra},
            HTTP_AUTHORIZATION=self.token,
        )

    def test_upload_requires_staff(self):
        res = self.client.post("/api/admin/resume/upload/", {})
        self.assertEqual(res.status_code, 401)

    def test_upload_makes_it_the_sites_cv(self):
        res = self.upload(note="Designed in Canva")
        self.assertEqual(res.status_code, 201, res.content)
        data = res.json()
        self.assertEqual(data["live"]["source"], "upload")
        self.assertEqual(data["live"]["version"], 1)
        version = data["versions"][0]
        self.assertEqual(version["source"], "upload")
        self.assertEqual(version["original_name"], "My CV (final).pdf")
        self.assertEqual(version["note"], "Designed in Canva")
        self.assertTrue(version["live"])
        # Visitors get a clean file name, whatever it was called on the computer.
        profile = Profile.objects.get()
        self.assertEqual(profile.cv_file.name, "cv/v1/Merci_Ruyanga_CV.pdf")
        self.assertTrue(profile.cv_file.read().startswith(b"%PDF"))
        public = self.client.get("/api/portfolio/").json()["profile"]["cv_file"]
        self.assertTrue(public.endswith("/cv/v1/Merci_Ruyanga_CV.pdf"))

    def test_upload_rejects_files_that_are_not_pdfs(self):
        cases = [
            (b"%PDF-1.7 ... %%EOF", "cv.docx", "Only PDF files"),
            (b"PK\x03\x04 a word file renamed", "cv.pdf", "isn't a valid PDF"),
            (b"%PDF-1.7 cut off half way", "cv.pdf", "incomplete"),
            (b"", "cv.pdf", "empty"),
        ]
        for data, name, message in cases:
            with self.subTest(name=name, message=message):
                res = self.upload(data, name)
                self.assertEqual(res.status_code, 400)
                self.assertIn(message, res.json()["file"])
        no_file = self.client.post("/api/admin/resume/upload/", {}, HTTP_AUTHORIZATION=self.token)
        self.assertEqual(no_file.status_code, 400)
        self.assertFalse(ResumeVersion.objects.exists())
        self.assertFalse(Profile.objects.get().cv_file)

    @override_settings(CV_UPLOAD_MAX_BYTES=1024)
    def test_upload_size_limit(self):
        res = self.upload(b"%PDF-1.7" + b" " * 2048 + b"%%EOF")
        self.assertEqual(res.status_code, 400)
        self.assertIn("The limit is 1 KB", str(res.json()["file"]))
        self.assertEqual(self.api("get", "").json()["upload_limit"], 1024)

    def test_uploads_and_builds_share_one_history(self):
        self.api("post", "publish/", {"content": self.content(), "note": "Built"})
        data = self.upload().json()
        self.assertEqual([(v["number"], v["source"]) for v in data["versions"]], [(2, "upload"), (1, "builder")])
        # The draft still matches the last built version, so there's nothing new to publish.
        self.assertFalse(data["unpublished"])
        # Both files are kept.
        for v in ResumeVersion.objects.all():
            self.assertTrue(v.file.storage.exists(v.file.name))

    def test_make_an_earlier_version_live_again(self):
        self.api("post", "publish/", {"content": self.content()})
        self.upload()
        res = self.api("post", "versions/1/publish/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual((data["live"]["source"], data["live"]["version"]), ("builder", 1))
        self.assertEqual([v["live"] for v in data["versions"]], [False, True])
        self.assertEqual(Profile.objects.get().cv_file.name, "cv/v1/Merci_Ruyanga_CV.pdf")
        self.assertEqual(self.api("post", "versions/99/publish/").status_code, 404)

    def test_uploaded_version_cant_be_loaded_into_the_editor(self):
        self.upload()
        res = self.api("post", "versions/1/restore/")
        self.assertEqual(res.status_code, 400)
        self.assertIn("Make live", res.json()["detail"])

    def test_profile_form_cant_replace_or_delete_the_cv(self):
        self.upload()
        res = self.client.patch(
            "/api/admin/profile/",
            {"cv_file": None, "title": "Engineer"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.token,
        )
        self.assertEqual(res.status_code, 200, res.content)
        profile = Profile.objects.get()
        self.assertEqual(profile.cv_file.name, "cv/v1/Merci_Ruyanga_CV.pdf")
        self.assertTrue(profile.cv_file.storage.exists(profile.cv_file.name))

    def test_import_from_portfolio(self):
        data = self.api("get", "import/").json()
        self.assertEqual(data["content"]["basics"]["name"], "Merci Ruyanga")
