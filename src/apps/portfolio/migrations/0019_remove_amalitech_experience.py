"""
Removes the AmaliTech "Backend Engineer" entry from Experience (the site's experience section).

Only that exact entry is removed; other AmaliTech mentions, such as a certificate issuer or the
published CV, are left alone. Reversing the migration puts the entry back as it was (unless there is no experience at all, as on a fresh install).
"""

from django.db import migrations

ROLE = "Backend Engineer"
COMPANY = "AmaliTech"
ENTRY = {
    "role": ROLE,
    "company": COMPANY,
    "location": "Kigali, Rwanda",
    "period": "Sept 2025 – Aug 2026",
    "is_current": False,
    "summary": "AI-powered backend microservices in an Agile team.",
    "highlights": "\n".join(
        [
            "Designed and built AI-powered backend microservices in Python, integrating AI/LLM "
            "capabilities into production APIs.",
            "Implemented event-driven communication between microservices with Apache Kafka for "
            "reliable, asynchronous processing.",
            "Deployed and maintained services on AWS with containerized, CI/CD-driven release workflows.",
            "Used Redis for caching, sessions, and queueing to reduce latency and improve throughput.",
        ]
    ),
    "technologies": "Python, Apache Kafka, Redis, AWS, Docker",
    "order": 1,
}


def remove(apps, schema_editor):
    Experience = apps.get_model("portfolio", "Experience")
    Experience.objects.filter(company__iexact=COMPANY, role__iexact=ROLE).delete()


def restore(apps, schema_editor):
    Experience = apps.get_model("portfolio", "Experience")
    jobs = Experience.objects.all()
    # An empty table is a fresh install (or a test database): nothing to put back.
    if jobs.exists() and not jobs.filter(company__iexact=COMPANY, role__iexact=ROLE).exists():
        Experience.objects.create(**ENTRY)


class Migration(migrations.Migration):
    dependencies = [("portfolio", "0018_rollback_content_model_cleanup")]

    operations = [migrations.RunPython(remove, restore)]
