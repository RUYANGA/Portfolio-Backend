from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from . import periods
from .images import ImageModelMixin, ImageSpec, SafeImageField, keep_name, slugify


def split_lines(value):
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


def split_commas(value):
    return [item.strip() for item in (value or "").split(",") if item.strip()]


class Ordered(models.Model):
    """`order` is the display order (exposed as display_order in the API); lower comes first."""

    order = models.PositiveIntegerField(default=0, db_index=True, help_text="Lower numbers appear first.")

    class Meta:
        abstract = True
        ordering = ["order", "id"]


def alt_required(field: str, alt_field: str = "") -> models.CheckConstraint:
    """Database guarantee that a stored image always has alt text."""
    return models.CheckConstraint(
        condition=Q(**{field: ""}) | ~Q(**{alt_field or f"{field}_alt": ""}),
        name=f"%(app_label)s_%(class)s_{field}_has_alt",
    )


def image_field(**kwargs) -> SafeImageField:
    return SafeImageField(upload_to=keep_name, blank=True, max_length=200, **kwargs)


class Profile(ImageModelMixin, models.Model):
    """Single profile record. The admin only allows one."""

    IMAGES = {"photo": ImageSpec(folder="profile", slug_from="name", alt_field="photo_alt")}

    name = models.CharField(max_length=120)
    title = models.CharField(max_length=120, help_text="e.g. Backend Engineer")
    headline = models.CharField(max_length=200, help_text="One sentence shown large in the hero.")
    summary = models.TextField(help_text="Short professional summary.")
    about = models.TextField(blank=True, help_text="A more personal paragraph for the About section.")
    location = models.CharField(max_length=120, blank=True)
    email = models.EmailField()
    secondary_email = models.EmailField(blank=True, help_text="Optional second address shown under the main email.")
    phone = models.CharField(max_length=40, blank=True)
    photo = image_field(width_field="photo_width", height_field="photo_height")
    photo_alt = models.CharField(max_length=200, blank=True, help_text="Describe the photo for screen readers.")
    photo_width = models.PositiveIntegerField(null=True, blank=True, editable=False)
    photo_height = models.PositiveIntegerField(null=True, blank=True, editable=False)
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

    class Meta:
        constraints = [alt_required("photo")]

    def clean(self):
        if not self.pk and Profile.objects.exists():
            raise ValidationError("Only one profile is allowed. Edit the existing one instead.")

    def default_alt(self, field):
        return f"Portrait of {self.name}"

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


class SkillGroup(Ordered):
    """A skill category, e.g. "Backend". Its skills are `Skill` rows (related name `items`)."""

    name = models.CharField(max_length=80)

    class Meta(Ordered.Meta):
        pass

    @property
    def skill_list(self) -> list[str]:
        # Uses prefetch_related("items") when the queryset has it.
        return [skill.name for skill in self.items.all()]

    def set_skills(self, names: list[str]) -> None:
        """
        Make the group hold exactly these skills, in this order. Skills that stay keep their
        proficiency and core flag, so the dashboard's simple list editor never wipes them.
        """
        firsts: dict[str, str] = {}
        for name in names:
            if name and name.strip():
                firsts.setdefault(name.strip().lower(), name.strip())  # duplicates ignored, any case
        clean = list(firsts.values())
        existing = {skill.name.lower(): skill for skill in self.items.all()}
        keep = []
        for position, name in enumerate(clean):
            skill = existing.pop(name.lower(), None) or Skill(group=self, name=name)
            skill.name, skill.order = name, position
            skill.save()
            keep.append(skill.pk)
        self.items.exclude(pk__in=keep).delete()

    def __str__(self):
        return self.name


class Skill(Ordered):
    class Proficiency(models.TextChoices):
        CORE = "core", "Core"
        PROFICIENT = "proficient", "Proficient"
        FAMILIAR = "familiar", "Familiar"

    group = models.ForeignKey(SkillGroup, related_name="items", on_delete=models.CASCADE)
    name = models.CharField(max_length=60)
    proficiency = models.CharField(
        max_length=12, choices=Proficiency.choices, blank=True, help_text="Leave empty until you've rated it."
    )
    is_core = models.BooleanField(
        default=False, db_index=True, help_text="Part of the short core stack shown first on the site."
    )

    class Meta(Ordered.Meta):
        constraints = [models.UniqueConstraint(fields=["group", "name"], name="portfolio_skill_unique_in_group")]

    def __str__(self):
        return self.name


class Company(models.Model):
    """An employer. Several roles at one company (e.g. two at AmaliTech) group under it."""

    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True)
    website_url = models.URLField(blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "companies"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:140] or "company"
        super().save(*args, **kwargs)

    @classmethod
    def named(cls, name: str) -> "Company":
        """The company with this name (case-insensitive), created if it's new."""
        name = (name or "").strip()
        company = cls.objects.filter(name__iexact=name).first()
        return company or cls.objects.create(name=name)

    def __str__(self):
        return self.name


class Experience(Ordered):
    class EmploymentType(models.TextChoices):
        FULL_TIME = "full_time", "Full-time"
        PART_TIME = "part_time", "Part-time"
        CONTRACT = "contract", "Contract"
        INTERNSHIP = "internship", "Internship"
        APPRENTICESHIP = "apprenticeship", "Apprenticeship"

    # Training roles: shown on the site, but not counted as engineering roles in the stats.
    TRAINING_TYPES = (EmploymentType.INTERNSHIP, EmploymentType.APPRENTICESHIP)

    role = models.CharField(max_length=120)
    company = models.ForeignKey(Company, related_name="roles", on_delete=models.PROTECT)
    employment_type = models.CharField(
        max_length=16, choices=EmploymentType.choices, blank=True, help_text="Leave empty if not yet set."
    )
    location = models.CharField(max_length=120, blank=True)
    start_date = models.DateField(null=True, blank=True, help_text="Use the 1st when only the month is known.")
    start_precision = models.CharField(max_length=5, choices=periods.PRECISIONS, default=periods.MONTH)
    end_date = models.DateField(null=True, blank=True, help_text="Empty while it's your current role.")
    end_precision = models.CharField(max_length=5, choices=periods.PRECISIONS, default=periods.MONTH)
    period = models.CharField(
        max_length=60,
        blank=True,
        help_text="Generated from the dates, e.g. Sept 2025 – Present. Free text only when there are no dates.",
    )
    is_current = models.BooleanField(default=False, help_text="Set from the dates: no end date means current.")
    summary = models.CharField(max_length=240, blank=True)
    technologies = models.CharField(max_length=300, blank=True, help_text="Comma-separated.")

    class Meta(Ordered.Meta):
        constraints = [
            models.CheckConstraint(
                condition=Q(start_date__isnull=True) | Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")),
                name="portfolio_experience_ends_after_start",
            )
        ]

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "The end date can't be before the start date."})
        if self.end_date and not self.start_date:
            raise ValidationError({"start_date": "Add a start date too."})

    def save(self, *args, **kwargs):
        if self.start_date:
            self.period = periods.format_period(
                self.start_date, self.start_precision, self.end_date, self.end_precision
            )
            self.is_current = self.end_date is None
        super().save(*args, **kwargs)

    def set_period_text(self, text: str) -> None:
        """Set dates from text like "Sept 2025 – Present" (what older dashboard versions send)."""
        parsed = periods.parse_period(text)
        self.period = (text or "").strip()
        if parsed is None:
            self.start_date = self.end_date = None
            return
        self.start_date, self.start_precision = parsed.start, parsed.start_precision
        self.end_date, self.end_precision = parsed.end, parsed.end_precision

    @property
    def is_training(self) -> bool:
        return self.employment_type in self.TRAINING_TYPES

    @property
    def highlight_list(self) -> list[str]:
        return [a.text for a in self.achievements.all()]

    def set_highlights(self, texts: list[str]) -> None:
        """Replace the achievements with these lines, keeping the metric of any line that stays."""
        clean = [t.strip() for t in texts if t and t.strip()]
        metrics = {a.text: a.metric for a in self.achievements.all()}
        self.achievements.all().delete()
        Achievement.objects.bulk_create(
            Achievement(experience=self, text=text, metric=metrics.get(text, ""), order=i)
            for i, text in enumerate(clean)
        )

    def __str__(self):
        return f"{self.role} at {self.company.name}"


class Achievement(Ordered):
    """One result in a role. `metric` is optional, e.g. "40% faster" or "12k users"."""

    experience = models.ForeignKey(Experience, related_name="achievements", on_delete=models.CASCADE)
    text = models.CharField(max_length=500)
    metric = models.CharField(max_length=80, blank=True, help_text='Optional headline number, e.g. "40% faster".')

    class Meta(Ordered.Meta):
        pass

    def __str__(self):
        return self.text[:60]


class Project(ImageModelMixin, Ordered):
    IMAGES = {
        "cover_image": ImageSpec(folder="projects", slug_from="slug", alt_field="cover_image_alt"),
        "architecture_diagram": ImageSpec(
            folder="projects", slug_from="slug", alt_field="architecture_alt_text", suffix="architecture"
        ),
    }

    class Status(models.TextChoices):
        PRODUCTION = "production", "In production"
        COMPLETED = "completed", "Completed"
        IN_PROGRESS = "in_progress", "In progress"

    title = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    tagline = models.CharField(max_length=200)
    description = models.TextField()
    problem = models.TextField(blank=True, help_text="What problem did it solve? Markdown. Shown on the project page.")
    approach = models.TextField(blank=True, help_text="The solution: how it was built. Markdown.")
    challenges = models.TextField(blank=True, help_text="Hard parts and how they were solved. Markdown.")
    role = models.TextField(blank=True, help_text="What you personally did on this project.")
    team_size = models.PositiveSmallIntegerField(null=True, blank=True)
    duration = models.CharField(max_length=60, blank=True, help_text="e.g. 6 months")
    url = models.URLField(blank=True, help_text="Live link, if public.")
    repo_url = models.URLField(blank=True)
    cover_image = image_field(width_field="cover_image_width", height_field="cover_image_height")
    cover_image_alt = models.CharField(max_length=200, blank=True)
    cover_image_width = models.PositiveIntegerField(null=True, blank=True, editable=False)
    cover_image_height = models.PositiveIntegerField(null=True, blank=True, editable=False)
    architecture_diagram = image_field(width_field="architecture_width", height_field="architecture_height")
    architecture_alt_text = models.CharField(
        max_length=300, blank=True, help_text="Describe the diagram's components and how data flows."
    )
    architecture_width = models.PositiveIntegerField(null=True, blank=True, editable=False)
    architecture_height = models.PositiveIntegerField(null=True, blank=True, editable=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PRODUCTION)
    stack = models.CharField(max_length=300, blank=True, help_text="Comma-separated. The full stack, in order.")
    stack_backend = models.CharField(max_length=300, blank=True, help_text="Comma-separated.")
    stack_frontend = models.CharField(max_length=300, blank=True, help_text="Comma-separated.")
    stack_infra = models.CharField(max_length=300, blank=True, help_text="Comma-separated: cloud, CI/CD, hosting.")
    stack_data = models.CharField(max_length=300, blank=True, help_text="Comma-separated: databases, caches, queues.")
    featured = models.BooleanField(default=False, db_index=True, help_text="Featured projects get a full case study.")

    class Meta(Ordered.Meta):
        constraints = [alt_required("cover_image"), alt_required("architecture_diagram", "architecture_alt_text")]
        indexes = [models.Index(fields=["featured", "order"], name="portfolio_project_featured_idx")]

    def default_alt(self, field):
        if field == "architecture_diagram":
            return f"Architecture diagram of {self.title}"
        return f"Screenshot of {self.title}"

    @property
    def tech_stack(self) -> dict[str, list[str]]:
        return {
            "backend": split_commas(self.stack_backend),
            "frontend": split_commas(self.stack_frontend),
            "infra": split_commas(self.stack_infra),
            "data": split_commas(self.stack_data),
        }

    def __str__(self):
        return self.title


class ImpactMetric(Ordered):
    """A measurable result of a project, e.g. "Requests/month: 12,000"."""

    project = models.ForeignKey(Project, related_name="metrics", on_delete=models.CASCADE)
    label = models.CharField(max_length=80, help_text='e.g. "Requests/month"')
    value = models.CharField(max_length=40, help_text='As shown, e.g. "12,000" or "99.9"')
    unit = models.CharField(max_length=20, blank=True, help_text='e.g. "%" or "ms"')
    context = models.CharField(max_length=200, blank=True, help_text="What the number refers to.")

    class Meta(Ordered.Meta):
        pass

    def __str__(self):
        return f"{self.label}: {self.value}{self.unit}"


class Lab(ImageModelMixin, Ordered):
    """A hands-on cloud lab: infrastructure built and deployed from a repository, shown in its own section."""

    IMAGES = {"diagram": ImageSpec(folder="labs", slug_from="slug", alt_field="diagram_alt")}

    title = models.CharField(max_length=140, unique=True)
    slug = models.SlugField(
        max_length=160, unique=True, blank=True, help_text="Page address. Made from the title when left empty."
    )
    category = models.CharField(max_length=60, help_text="Short topic shown as a badge, e.g. Networking & security.")
    provider = models.CharField(max_length=40, default="AWS", help_text="Cloud platform, e.g. AWS.")
    summary = models.TextField(help_text="Two or three sentences: what was built and why.")
    highlights = models.TextField(blank=True, help_text="One key outcome per line. The first three are shown.")
    services = models.CharField(max_length=400, blank=True, help_text="Comma-separated, e.g. VPC, ALB, ECS Fargate")
    repo_url = models.URLField(blank=True)
    diagram = image_field(
        width_field="diagram_width", height_field="diagram_height", help_text="Architecture diagram, shown on the card."
    )
    diagram_alt = models.CharField(max_length=300, blank=True)
    diagram_width = models.PositiveIntegerField(null=True, blank=True, editable=False)
    diagram_height = models.PositiveIntegerField(null=True, blank=True, editable=False)
    completed = models.CharField(max_length=40, blank=True, help_text="As it should appear, e.g. Oct 2026")

    class Meta(Ordered.Meta):
        constraints = [alt_required("diagram")]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)[:160]
        super().save(*args, **kwargs)

    def default_alt(self, field):
        return f"Architecture diagram of {self.title}"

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


class Certification(ImageModelMixin, Ordered):
    IMAGES = {"image": ImageSpec(folder="certificates", slug_from="name", alt_field="image_alt")}

    name = models.CharField(max_length=160)
    issuer = models.CharField(max_length=120, blank=True)
    year = models.CharField(max_length=10, blank=True)
    credential_url = models.URLField(blank=True)
    image = image_field(
        width_field="image_width",
        height_field="image_height",
        help_text="Picture of the certificate, shown on the site.",
    )
    image_alt = models.CharField(max_length=200, blank=True)
    image_width = models.PositiveIntegerField(null=True, blank=True, editable=False)
    image_height = models.PositiveIntegerField(null=True, blank=True, editable=False)

    class Meta(Ordered.Meta):
        constraints = [alt_required("image")]

    def default_alt(self, field):
        issuer = f" issued by {self.issuer}" if self.issuer else ""
        return f"{self.name} certificate{issuer}"

    def __str__(self):
        return self.name


class Testimonial(ImageModelMixin, Ordered):
    """A recommendation from someone you worked with. Hidden until is_published is ticked."""

    IMAGES = {"photo": ImageSpec(folder="testimonials", slug_from="name", alt_field="photo_alt")}

    name = models.CharField(max_length=120)
    title = models.CharField(max_length=120, help_text="Their job title.")
    company = models.CharField(max_length=120, blank=True)
    relationship = models.CharField(max_length=160, blank=True, help_text='e.g. "Managed Merci at AmaliTech"')
    quote = models.TextField(max_length=1200)
    photo = image_field(width_field="photo_width", height_field="photo_height")
    photo_alt = models.CharField(max_length=200, blank=True)
    photo_width = models.PositiveIntegerField(null=True, blank=True, editable=False)
    photo_height = models.PositiveIntegerField(null=True, blank=True, editable=False)
    linkedin_url = models.URLField(blank=True)
    is_published = models.BooleanField(default=False, help_text="Only published testimonials appear on the site.")

    class Meta(Ordered.Meta):
        constraints = [alt_required("photo")]
        indexes = [models.Index(fields=["is_published", "order"], name="portfolio_testimonial_pub_idx")]

    def default_alt(self, field):
        return f"Photo of {self.name}"

    def __str__(self):
        return f"{self.name}, {self.title}"


class ContactSubject(Ordered):
    """A subject visitors pick from in the contact form, so messages arrive already sorted."""

    label = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True, help_text="Only active subjects are offered on the site.")

    class Meta(Ordered.Meta):
        pass

    def __str__(self):
        return self.label


class ContactMessage(models.Model):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=160, blank=True)
    message = models.TextField(max_length=5000)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name}: {self.subject or self.message[:40]}"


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


class AdminMutationReceipt(models.Model):
    """A replay-safe record of an admin write sent with an Idempotency-Key."""

    key = models.CharField(max_length=80, unique=True)
    token_hash = models.CharField(max_length=64)
    method = models.CharField(max_length=8)
    path = models.CharField(max_length=255)
    body_hash = models.CharField(max_length=64)
    status = models.PositiveSmallIntegerField()
    body = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.key
