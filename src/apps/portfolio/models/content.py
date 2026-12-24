"""What the portfolio shows: skills, experience, projects, cloud labs, education and certifications."""

from django.db import models

from .base import Ordered, split_commas


class SkillGroup(Ordered):
    name = models.CharField(max_length=80)
    skills = models.TextField(help_text="Comma-separated, e.g. Python, Django, FastAPI")

    class Meta(Ordered.Meta):
        pass

    @property
    def skill_list(self):
        return split_commas(self.skills)

    def __str__(self):
        return self.name


class Experience(Ordered):
    role = models.CharField(max_length=120)
    company = models.CharField(max_length=120)
    location = models.CharField(max_length=120, blank=True)
    period = models.CharField(max_length=60, help_text="As it should appear, e.g. 2023 – Present")
    is_current = models.BooleanField(default=False)
    summary = models.CharField(max_length=240, blank=True)
    highlights = models.TextField(blank=True, help_text="One achievement per line.")
    technologies = models.CharField(max_length=300, blank=True, help_text="Comma-separated.")

    class Meta(Ordered.Meta):
        pass

    def __str__(self):
        return f"{self.role} at {self.company}"


class Project(Ordered):
    class Status(models.TextChoices):
        PRODUCTION = "production", "In production"
        COMPLETED = "completed", "Completed"
        IN_PROGRESS = "in_progress", "In progress"

    title = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    tagline = models.CharField(max_length=200)
    description = models.TextField()
    problem = models.TextField(blank=True, help_text="What problem did it solve? Shown on the project page.")
    approach = models.TextField(blank=True, help_text="How you built it and your contribution.")
    url = models.URLField(blank=True, help_text="Live link, if public.")
    repo_url = models.URLField(blank=True)
    cover_image = models.ImageField(upload_to="projects/", blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PRODUCTION)
    stack = models.CharField(max_length=300, blank=True, help_text="Comma-separated.")
    featured = models.BooleanField(default=False, help_text="Featured projects get a full case study.")

    class Meta(Ordered.Meta):
        pass

    def __str__(self):
        return self.title


class Lab(Ordered):
    """A hands-on cloud lab: infrastructure built and deployed from a repository, shown in its own section."""

    title = models.CharField(max_length=140, unique=True)
    category = models.CharField(max_length=60, help_text="Short topic shown as a badge, e.g. Networking & security.")
    provider = models.CharField(max_length=40, default="AWS", help_text="Cloud platform, e.g. AWS.")
    summary = models.TextField(help_text="Two or three sentences: what was built and why.")
    highlights = models.TextField(blank=True, help_text="One key outcome per line. The first three are shown.")
    services = models.CharField(max_length=400, blank=True, help_text="Comma-separated, e.g. VPC, ALB, ECS Fargate")
    repo_url = models.URLField(blank=True)
    diagram = models.ImageField(upload_to="labs/", blank=True, help_text="Architecture diagram, shown on the card.")
    completed = models.CharField(max_length=40, blank=True, help_text="As it should appear, e.g. Oct 2026")

    class Meta(Ordered.Meta):
        pass

    def __str__(self):
        return self.title


class Education(Ordered):
    degree = models.CharField(max_length=160)
    institution = models.CharField(max_length=200)
    period = models.CharField(max_length=60, blank=True)
    coursework = models.TextField(blank=True)

    class Meta(Ordered.Meta):
        verbose_name_plural = "education"

    def __str__(self):
        return self.degree


class Certification(Ordered):
    name = models.CharField(max_length=160)
    issuer = models.CharField(max_length=120, blank=True)
    year = models.CharField(max_length=10, blank=True)
    credential_url = models.URLField(blank=True)
    description = models.TextField(blank=True, help_text="What the course covered, shown on the card.")
    image = models.ImageField(
        upload_to="certificates/", blank=True, help_text="Picture of the certificate, shown on the site."
    )

    class Meta(Ordered.Meta):
        pass

    def __str__(self):
        return self.name
