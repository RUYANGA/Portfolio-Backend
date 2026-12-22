"""The CV: the draft being edited and every published PDF version."""

from django.db import models


class Resume(models.Model):
    """
    The CV built in the dashboard (single record). `content` holds its sections as structured data
    (see resume_pdf.py); publishing renders it to PDF, keeps a numbered version and makes that PDF
    the site's CV.
    """

    content = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "CV"


def resume_version_path(instance: "ResumeVersion", filename: str) -> str:
    # A folder per version keeps a clean file name for visitors (Name_CV.pdf) and gives every
    # publish a new URL, so browsers and caches never show an old copy.
    return f"cv/v{instance.number}/{filename}"


class ResumeVersion(models.Model):
    """
    A published CV: the PDF visitors downloaded and where it came from. A version built in the
    dashboard keeps the content it was rendered from; an uploaded PDF keeps its original file name.
    """

    BUILDER = "builder"
    UPLOAD = "upload"
    SOURCES = [(BUILDER, "Built in the dashboard"), (UPLOAD, "Uploaded PDF")]

    number = models.PositiveIntegerField(unique=True)
    source = models.CharField(max_length=10, choices=SOURCES, default=BUILDER)
    content = models.JSONField(default=dict, blank=True)
    file = models.FileField(upload_to=resume_version_path)
    original_name = models.CharField(max_length=255, blank=True, help_text="File name on the uploader's computer.")
    size = models.PositiveIntegerField(null=True, blank=True, help_text="File size in bytes.")
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]

    def __str__(self):
        return f"CV v{self.number}"
