"""
Fills in the descriptions of the certificates that were on the site before the field existed.

Seeding never changes existing records, so they would otherwise stay empty. A description already
written in the dashboard is kept. On a fresh install there is nothing to fill; the seed has the text.
"""

from django.db import migrations

DESCRIPTIONS = {
    "AWS Certified Cloud Practitioner": (
        "Foundational AWS certification earned by passing the CLF-C02 exam in October 2026 and valid "
        "until October 2029. Covers cloud concepts, security and compliance, cloud technology and "
        "services, and billing, pricing and support."
    ),
    "Cyber Security Awareness": (
        "Completed 23 IT security e-learning modules through AmaliTech in December 2026. Topics included "
        "phishing and email security, password security, mobile security, social engineering, insider "
        "threats, shadow IT and responding to security incidents."
    ),
    "Machine Learning Foundations": (
        "Professional course completed in August 2026. Covered an introduction to machine learning, data "
        "preparation and Python tooling, supervised learning algorithms, unsupervised learning and an "
        "introduction to neural networks, ending with a final assessment."
    ),
    "Backend Development with Node.js": (
        "Professional course completed in July 2026. Covered Node.js core concepts, building APIs with "
        "Express.js, working with databases, authentication and authorization, advanced middleware and "
        "file handling, testing, security and deployment."
    ),
    "AI Literacy": (
        "IBM SkillsBuild learning plan completed in December 2025. An introduction to artificial "
        "intelligence: its core concepts, how it is used in practice and the ethical questions it "
        "raises."
    ),
    "Introduction to Cybersecurity": (
        "Cisco Networking Academy course completed in August 2025. An introduction to common cyber "
        "threats and attacks, protecting personal data and privacy, and how organizations defend their "
        "systems."
    ),
    "JavaScript Algorithms and Data Structures": (
        "Developer certification earned in May 2025, representing approximately 300 hours of work. "
        "Covers JavaScript fundamentals, ES6, regular expressions, debugging, data structures, algorithm "
        "scripting, and object-oriented and functional programming."
    ),
    "Pro JavaScript Backend Developer": (
        "Udemy course of 21.5 hours taught by iNeuron Intelligence, completed in October 2024. Focused "
        "on professional backend development with JavaScript."
    ),
    "AI Career Essentials": (
        "Eight-week ALX programme in AI-augmented professional development skills for the digital age, "
        "completed in July 2024."
    ),
}


def fill(apps, schema_editor):
    Certification = apps.get_model("portfolio", "Certification")
    for name, description in DESCRIPTIONS.items():
        Certification.objects.filter(name=name, description="").update(description=description)


class Migration(migrations.Migration):
    dependencies = [("portfolio", "0020_certification_description")]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
