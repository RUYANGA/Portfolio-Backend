"""The owner's profile (a single record) and their social links."""

from django.core.exceptions import ValidationError
from django.db import models

from .base import Ordered


class Profile(models.Model):
    """Single profile record. The admin only allows one."""

    name = models.CharField(max_length=120)
    title = models.CharField(max_length=120, help_text="e.g. Backend Engineer")
    headline = models.CharField(max_length=200, help_text="One sentence shown large in the hero.")
    summary = models.TextField(help_text="Short professional summary.")
    about = models.TextField(blank=True, help_text="A more personal paragraph for the About section.")
    location = models.CharField(max_length=120, blank=True)
    email = models.EmailField()
    secondary_email = models.EmailField(blank=True, help_text="Optional second address shown under the main email.")
    phone = models.CharField(max_length=40, blank=True)
    photo = models.ImageField(upload_to="profile/", blank=True)
    cv_file = models.FileField(upload_to="cv/", blank=True, help_text="PDF visitors can download.")
    available_for_work = models.BooleanField(default=True)
    years_experience = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Shown as “N+ years” in the stats strip. Leave empty to hide it."
    )

    # Site copy: the headings and intros around each section, so wording changes need no code.
    availability_text = models.CharField(
        max_length=120,
        blank=True,
        default="Available for backend & full-stack roles",
        help_text="Badge at the top of the hero, shown while “available for work” is ticked.",
    )
    about_heading = models.CharField(max_length=120, default="Engineering systems people rely on")
    experience_intro = models.CharField(
        max_length=300,
        blank=True,
        default="Backend and full-stack engineering roles, building and running systems in production.",
    )
    projects_intro = models.CharField(
        max_length=300,
        blank=True,
        default="Systems built for real users. Each one covers the problem and how I solved it.",
    )
    skills_intro = models.CharField(
        max_length=300,
        blank=True,
        default="The languages, frameworks, and infrastructure I use to design, build, and run production systems.",
    )
    contact_heading = models.CharField(max_length=120, default="Let’s build something reliable")
    contact_intro = models.TextField(
        blank=True,
        default=(
            "Hiring for a backend or full-stack role, or have a system that needs building? "
            "I usually reply within two working days."
        ),
    )
    meta_description = models.CharField(
        max_length=300,
        blank=True,
        help_text="Short description used by search engines and link previews.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if not self.pk and Profile.objects.exists():
            raise ValidationError("Only one profile is allowed. Edit the existing one instead.")

    def __str__(self):
        return self.name


class SocialLink(Ordered):
    profile = models.ForeignKey(Profile, related_name="socials", on_delete=models.CASCADE)
    label = models.CharField(max_length=40)
    url = models.CharField(max_length=300, help_text="Full URL, or mailto:you@example.com")

    class Meta(Ordered.Meta):
        pass

    def __str__(self):
        return self.label
