"""
Content model upgrade, step 2 of 3 (rolled back by 0016-0018): move existing content into the new structure, and fix data errors.

- Each experience's company text becomes a Company record; its highlight lines become Achievements.
- Free-text periods ("Sept 2025 – Present") become start/end dates with their precision.
- Internships get employment_type "internship". Other types are left empty to be set in the
  dashboard: they aren't recorded anywhere yet.
- The AmaliTech entry is corrected to match the CV: "Backend & AI Engineering Apprentice",
  Jun 2026 – Dec 2026, an apprenticeship (offer letter of 15 June 2026). It's only changed while it
  still holds the old seeded values, so an entry edited in the dashboard is left alone. The CV
  builder's draft gets the same correction.
- Skill groups' comma-separated text becomes Skill rows.
- Labs get slugs, made the same way the site already builds lab links from titles.
- Project stacks are also split into backend / frontend / infra / data where the technology is known.
- Stored images get descriptive alt text, so the "image has alt text" constraints in 0015 hold.
"""

import re
import unicodedata
from datetime import date

from django.db import migrations

# Self-contained copies of the helpers this migration used (the modules were removed in 0016-0018's
# rollback). Same behaviour as when it first ran.
_MONTHS = {
    **{
        m: i
        for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sept", "oct", "nov", "dec"], 1)
    },
    "sep": 9,
    **{
        m: i
        for i, m in enumerate(
            [
                "january",
                "february",
                "march",
                "april",
                "may",
                "june",
                "july",
                "august",
                "september",
                "october",
                "november",
                "december",
            ],
            1,
        )
    },
}
_POINT = r"(?:(?P<{p}month>[A-Za-z]+)\.?\s+)?(?P<{p}year>\d{{4}})"
_PERIOD = re.compile(
    r"^\s*"
    + _POINT.format(p="s")
    + r"\s*(?:–|—|-|to)\s*(?:(?P<present>present|now|current)|"
    + _POINT.format(p="e")
    + r")\s*$",
    re.IGNORECASE,
)


class _Period:
    def __init__(self, start, start_precision, end, end_precision):
        self.start, self.start_precision, self.end, self.end_precision = start, start_precision, end, end_precision


def _point(month, year):
    if not month:
        return date(int(year), 1, 1), "year"
    number = _MONTHS.get(month.lower())
    return (date(int(year), number, 1), "month") if number else None


def parse_period(text):
    match = _PERIOD.match(text or "")
    if not match:
        return None
    start = _point(match["smonth"], match["syear"])
    if start is None:
        return None
    if match["present"]:
        return _Period(start[0], start[1], None, "month")
    end = _point(match["emonth"], match["eyear"])
    return _Period(start[0], start[1], end[0], end[1]) if end else None


def slugify(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", text.replace("&", " and ")).strip("-")


OLD_AMALITECH = {"role": "Backend Engineer", "period": "Sept 2025 – Aug 2026"}
APPRENTICESHIP = {
    "role": "Backend & AI Engineering Apprentice",
    "period": "Jun 2026 – Dec 2026",
    "summary": "Mentor-led backend and AI engineering apprenticeship building production-ready Python services.",
    "technologies": "Python, Django, Django REST Framework, FastAPI, Apache Kafka, PostgreSQL, Redis, Docker, AWS",
    "bullets": [
        "Completed a structured, mentor-led backend and AI engineering apprenticeship focused on building "
        "production-ready Python services.",
        "Built RESTful APIs with Django and Django REST Framework, and high-performance asynchronous services with "
        "FastAPI (Pydantic validation, auto-generated OpenAPI documentation).",
        "Integrated AI into backend services: LLM API integration, prompt engineering, and AI-powered endpoints "
        "served through FastAPI and Django.",
        "Designed and developed microservices communicating through event-driven patterns with Apache Kafka for "
        "reliable, loosely coupled, asynchronous processing.",
        "Containerized services with Docker and deployed them to AWS using CI/CD pipelines, applying cloud best "
        "practices for security, scalability, and cost.",
        "Applied professional backend practices: PostgreSQL data modeling, Redis caching, JWT/OAuth2 "
        "authentication, automated testing with Pytest, logging, and monitoring.",
        "Worked in Agile/Scrum teams on real project work, taking part in sprint planning, code reviews, and pair "
        "programming with senior engineers.",
    ],
}

STACK_BUCKETS = {
    "backend": {
        "node.js",
        "nestjs",
        "express",
        "hono",
        "python",
        "django",
        "django rest framework",
        "fastapi",
        "graphql",
        "rest apis",
        "java",
        "spring",
        "go",
    },
    "frontend": {
        "react",
        "next.js",
        "vite",
        "vue",
        "angular",
        "tailwind css",
        "react native",
        "flutter",
        "typescript",
        "javascript",
    },
    "infra": {"aws", "azure", "microsoft azure", "docker", "kubernetes", "nginx", "ci/cd", "coolify", "linux"},
    "data": {"postgresql", "mysql", "mongodb", "redis", "prisma orm", "apache kafka", "sqlite", "elasticsearch"},
}


def lines(text):
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def commas(text):
    return [item.strip() for item in (text or "").split(",") if item.strip()]


def unique_slug(base, taken, limit):
    slug = (base or "item")[:limit]
    n = 2
    while slug in taken:
        suffix = f"-{n}"
        slug = f"{base[: limit - len(suffix)]}{suffix}"
        n += 1
    taken.add(slug)
    return slug


def experiences(apps):
    Company = apps.get_model("portfolio", "Company")
    Experience = apps.get_model("portfolio", "Experience")
    Achievement = apps.get_model("portfolio", "Achievement")
    taken = set(Company.objects.values_list("slug", flat=True))
    for job in Experience.objects.all():
        name = (job.company or "").strip() or "Unknown"
        company = Company.objects.filter(name__iexact=name).first()
        if company is None:
            company = Company.objects.create(name=name, slug=unique_slug(slugify(name), taken, 140))
        job.company_ref = company

        if name.lower() == "amalitech" and job.role == OLD_AMALITECH["role"] and job.period == OLD_AMALITECH["period"]:
            job.role = APPRENTICESHIP["role"]
            job.period = APPRENTICESHIP["period"]
            job.summary = APPRENTICESHIP["summary"]
            job.technologies = APPRENTICESHIP["technologies"]
            job.highlights = "\n".join(APPRENTICESHIP["bullets"])
            job.employment_type = "apprenticeship"
        elif "intern" in job.role.lower() and not job.employment_type:
            job.employment_type = "internship"

        parsed = parse_period(job.period)
        if parsed:
            job.start_date, job.start_precision = parsed.start, parsed.start_precision
            job.end_date, job.end_precision = parsed.end, parsed.end_precision
            job.is_current = parsed.end is None
        job.save()

        for order, text in enumerate(lines(job.highlights)):
            Achievement.objects.create(experience=job, text=text[:500], order=order)


def cv_drafts(apps):
    Resume = apps.get_model("portfolio", "Resume")
    for resume in Resume.objects.all():
        jobs = list((resume.content or {}).get("experience") or [])
        changed = False
        for job in jobs:
            if (
                str(job.get("company", "")).lower() == "amalitech"
                and job.get("role") == OLD_AMALITECH["role"]
                and job.get("period") == OLD_AMALITECH["period"]
            ):
                job.update(
                    role=APPRENTICESHIP["role"], period=APPRENTICESHIP["period"], bullets=APPRENTICESHIP["bullets"]
                )
                changed = True
        if changed:
            resume.content = {**resume.content, "experience": jobs}
            resume.save(update_fields=["content"])


def skills(apps):
    SkillGroup = apps.get_model("portfolio", "SkillGroup")
    Skill = apps.get_model("portfolio", "Skill")
    for group in SkillGroup.objects.all():
        seen = set()
        for order, name in enumerate(commas(group.skills)):
            if name.lower() in seen:
                continue
            seen.add(name.lower())
            Skill.objects.create(group=group, name=name[:60], order=order)


def projects(apps):
    Project = apps.get_model("portfolio", "Project")
    for project in Project.objects.all():
        buckets = {key: [] for key in STACK_BUCKETS}
        for tech in commas(project.stack):
            for key, known in STACK_BUCKETS.items():
                if tech.lower() in known:
                    buckets[key].append(tech)
                    break
        project.stack_backend = ", ".join(buckets["backend"])
        project.stack_frontend = ", ".join(buckets["frontend"])
        project.stack_infra = ", ".join(buckets["infra"])
        project.stack_data = ", ".join(buckets["data"])
        if project.cover_image and not project.cover_image_alt:
            project.cover_image_alt = f"Screenshot of {project.title}"
        project.save()


def labs(apps):
    Lab = apps.get_model("portfolio", "Lab")
    taken = set()
    for lab in Lab.objects.order_by("order", "id"):
        lab.slug = unique_slug(slugify(lab.title), taken, 160)
        if lab.diagram and not lab.diagram_alt:
            lab.diagram_alt = f"Architecture diagram of {lab.title}"
        lab.save()


def alt_text(apps):
    Profile = apps.get_model("portfolio", "Profile")
    Certification = apps.get_model("portfolio", "Certification")
    for profile in Profile.objects.exclude(photo=""):
        if not profile.photo_alt:
            profile.photo_alt = f"Portrait of {profile.name}"
            profile.save()
    for cert in Certification.objects.exclude(image=""):
        if not cert.image_alt:
            issuer = f" issued by {cert.issuer}" if cert.issuer else ""
            cert.image_alt = f"{cert.name} certificate{issuer}"
            cert.save()


def forwards(apps, schema_editor):
    experiences(apps)
    cv_drafts(apps)
    skills(apps)
    projects(apps)
    labs(apps)
    alt_text(apps)


class Migration(migrations.Migration):
    dependencies = [("portfolio", "0013_content_model_upgrade")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
