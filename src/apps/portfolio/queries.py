"""
Querysets for content, with their related rows loaded up front.

Every endpoint builds on these so that serializing a list costs a fixed number of queries,
whatever its length (tests/test_query_counts.py pins the numbers).
"""

from django.db.models import Prefetch, QuerySet

from .models import Achievement, Company, Experience, ImpactMetric, Lab, Project, Skill, SkillGroup, Testimonial


def skill_groups() -> QuerySet[SkillGroup]:
    return SkillGroup.objects.prefetch_related(Prefetch("items", queryset=Skill.objects.order_by("order", "id")))


def experiences() -> QuerySet[Experience]:
    return Experience.objects.select_related("company").prefetch_related(
        Prefetch("achievements", queryset=Achievement.objects.order_by("order", "id"))
    )


def companies() -> QuerySet[Company]:
    """Companies that have roles, each with its roles (most recent first) and their achievements."""
    roles = experiences().order_by("-start_date", "order", "id")
    return Company.objects.filter(roles__isnull=False).distinct().prefetch_related(Prefetch("roles", queryset=roles))


def projects() -> QuerySet[Project]:
    return Project.objects.prefetch_related(Prefetch("metrics", queryset=ImpactMetric.objects.order_by("order", "id")))


def labs() -> QuerySet[Lab]:
    return Lab.objects.all()


def published_testimonials() -> QuerySet[Testimonial]:
    return Testimonial.objects.filter(is_published=True)
