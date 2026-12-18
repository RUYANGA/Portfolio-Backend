"""
Roll back the content model upgrade, step 2 of 3: copy the content back into the original columns.

- Each experience gets its company name back as text, and its achievements back as highlight lines.
- Each skill group gets its skills back as one comma-separated list, in their order.
- The AmaliTech entry returns to what it was before 0014, but only while it still holds the values
  0014 wrote, so anything edited in the dashboard since then is kept. Same for the CV builder draft.
- Image names longer than the original 100-character column are shortened (the file is copied
  to the shorter name first), so 0018 can restore the original column size safely.
"""

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import migrations

APPRENTICESHIP = {"role": "Backend & AI Engineering Apprentice", "period": "Jun 2026 – Dec 2026"}
ORIGINAL_AMALITECH = {
    "role": "Backend Engineer",
    "period": "Sept 2025 – Aug 2026",
    "summary": "AI-powered backend microservices in an Agile team.",
    "technologies": "Python, Apache Kafka, Redis, AWS, Docker",
    "highlights": [
        "Designed and built AI-powered backend microservices in Python, integrating AI/LLM capabilities into "
        "production APIs.",
        "Implemented event-driven communication between microservices with Apache Kafka for reliable, "
        "asynchronous processing.",
        "Deployed and maintained services on AWS with containerized, CI/CD-driven release workflows.",
        "Used Redis for caching, sessions, and queueing to reduce latency and improve throughput.",
    ],
}
ORIGINAL_CV_BULLETS = [
    "Designed and built AI-powered backend microservices in Python, integrating AI/LLM capabilities into "
    "production APIs.",
    "Implemented event-driven communication between microservices with Apache Kafka for reliable, "
    "asynchronous processing.",
    "Deployed and maintained backend services on AWS with containerized, CI/CD-driven release workflows.",
    "Used Redis for caching, session management, and queueing to reduce latency and improve throughput.",
    "Worked in an Agile/Scrum team, contributing to sprint planning, code reviews, and cross-functional "
    "delivery with product and QA.",
]
ORIGINAL_NAME_LENGTH = 100
IMAGE_FIELDS = {
    "Profile": ["photo"],
    "Project": ["cover_image"],
    "Lab": ["diagram"],
    "Certification": ["image"],
}


def experiences(apps):
    Experience = apps.get_model("portfolio", "Experience")
    Achievement = apps.get_model("portfolio", "Achievement")
    for job in Experience.objects.select_related("company_ref"):
        job.company = job.company_ref.name[:120]
        lines = Achievement.objects.filter(experience=job).order_by("order", "id").values_list("text", flat=True)
        job.highlights = "\n".join(lines)
        if (
            job.company.lower() == "amalitech"
            and job.role == APPRENTICESHIP["role"]
            and job.period == APPRENTICESHIP["period"]
        ):
            job.role = ORIGINAL_AMALITECH["role"]
            job.period = ORIGINAL_AMALITECH["period"]
            job.summary = ORIGINAL_AMALITECH["summary"]
            job.technologies = ORIGINAL_AMALITECH["technologies"]
            job.highlights = "\n".join(ORIGINAL_AMALITECH["highlights"])
            job.is_current = False
        job.save()


def cv_drafts(apps):
    Resume = apps.get_model("portfolio", "Resume")
    for resume in Resume.objects.all():
        jobs = list((resume.content or {}).get("experience") or [])
        changed = False
        for job in jobs:
            if (
                str(job.get("company", "")).lower() == "amalitech"
                and job.get("role") == APPRENTICESHIP["role"]
                and job.get("period") == APPRENTICESHIP["period"]
            ):
                job.update(
                    role=ORIGINAL_AMALITECH["role"], period=ORIGINAL_AMALITECH["period"], bullets=ORIGINAL_CV_BULLETS
                )
                changed = True
        if changed:
            resume.content = {**resume.content, "experience": jobs}
            resume.save(update_fields=["content"])


def skills(apps):
    SkillGroup = apps.get_model("portfolio", "SkillGroup")
    Skill = apps.get_model("portfolio", "Skill")
    for group in SkillGroup.objects.all():
        names = Skill.objects.filter(group=group).order_by("order", "id").values_list("name", flat=True)
        group.skills = ", ".join(names)
        group.save(update_fields=["skills"])


def short_image_names(apps):
    # Names are read with values_list, not by loading records: loading an image record fills in
    # missing width/height by opening the file, which fails if a media file has gone missing.
    for model_name, fields in IMAGE_FIELDS.items():
        Model = apps.get_model("portfolio", model_name)
        for field in fields:
            for pk, name in Model.objects.values_list("pk", field):
                name = name or ""
                if len(name) <= ORIGINAL_NAME_LENGTH:
                    continue
                folder, _, filename = name.rpartition("/")
                stem, dot, ext = filename.rpartition(".")
                keep = ORIGINAL_NAME_LENGTH - len(folder) - len(ext) - 12  # room for "/", "." and a suffix
                short = f"{folder}/{stem[:keep]}{dot}{ext}"
                if default_storage.exists(name):
                    with default_storage.open(name) as fh:
                        short = default_storage.save(short, ContentFile(fh.read()))
                Model.objects.filter(pk=pk).update(**{field: short})


def forwards(apps, schema_editor):
    experiences(apps)
    cv_drafts(apps)
    skills(apps)
    short_image_names(apps)


class Migration(migrations.Migration):
    dependencies = [("portfolio", "0016_rollback_content_model_prepare")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
