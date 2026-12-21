"""
Small read-only endpoints for the "live API" panel in the hero.

GET /api/projects/random/        one project
GET /api/labs/random/            one cloud lab
GET /api/experience/current/     the current role (or the latest one)
GET /api/skills/random/          one skill group
GET /api/certifications/random/  one certification
GET /api/stats/                  counts across the whole portfolio

Caching: the random endpoints cache the *pool* of candidates and pick from it on every request,
so "Send again" still shows something new without touching the database. The pools, the current
role and the stats counts are invalidated whenever portfolio content changes (apps/caching.py).
"""

import random
from collections.abc import Callable

from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.booking.models import MeetingType
from apps.caching import Tag, cached, cached_response
from apps.portfolio.models import Certification, Experience, Lab, Profile, Project, SkillGroup, split_commas

LIST_LIMIT = 5  # keep responses short enough to read in the panel


def not_found(what: str) -> Response:
    return Response({"detail": f"No {what} yet."}, status=404)


class RandomPickView(APIView):
    """Serve one random item from a cached pool. Responses vary on purpose: never stored by clients."""

    name = ""
    what = ""

    def pool(self) -> list[dict]:
        raise NotImplementedError

    def get(self, request):
        items, _, hit = cached(f"pool:{self.name}", self.pool, tags=[Tag.PORTFOLIO])
        headers = {"X-Cache": "HIT" if hit else "MISS", "Cache-Control": "no-store"}
        if not items:
            return Response({"detail": f"No {self.what} yet."}, status=404, headers=headers)
        # Security lint (bandit B311): display variety, not security.
        return Response(random.choice(items), headers=headers)  # nosec B311


class RandomProjectView(RandomPickView):
    name, what = "projects", "projects"

    def pool(self) -> list[dict]:
        return [
            {
                "title": project.title,
                "tagline": project.tagline,
                "status": project.get_status_display(),
                "stack": split_commas(project.stack)[:LIST_LIMIT],
                "live_url": project.url or None,
            }
            for project in Project.objects.all()
        ]


class RandomLabView(RandomPickView):
    name, what = "labs", "labs"

    def pool(self) -> list[dict]:
        return [
            {
                "title": lab.title,
                "provider": lab.provider,
                "topic": lab.category,
                "services": split_commas(lab.services)[:LIST_LIMIT],
                "completed": lab.completed or None,
            }
            for lab in Lab.objects.all()
        ]


class RandomSkillGroupView(RandomPickView):
    name, what = "skills", "skills"

    def pool(self) -> list[dict]:
        return [
            {"group": group.name, "count": len(skills), "skills": skills[: LIST_LIMIT + 1]}
            for group in SkillGroup.objects.all()
            for skills in [group.skill_list]
        ]


class RandomCertificationView(RandomPickView):
    name, what = "certifications", "certifications"

    def pool(self) -> list[dict]:
        return [
            {
                "name": cert.name,
                "issuer": cert.issuer or None,
                "year": cert.year or None,
                "verifiable": bool(cert.credential_url),
            }
            for cert in Certification.objects.all()
        ]


class NotFound(Exception):
    """Raised inside a cache build so a 404 is never stored."""


def cached_or_404(name: str, request, build: Callable[[], dict], what: str) -> Response:
    try:
        return cached_response(name, request, build, tags=[Tag.PORTFOLIO])
    except NotFound:
        return not_found(what)


class CurrentExperienceView(APIView):
    def get(self, request):
        return cached_or_404("experience:current", request, self.build, "experience")

    @staticmethod
    def build() -> dict:
        job = Experience.objects.filter(is_current=True).first() or Experience.objects.first()
        if job is None:
            raise NotFound
        return {
            "role": job.role,
            "company": job.company,
            "period": job.period,
            "current": job.is_current,
            "technologies": split_commas(job.technologies)[:LIST_LIMIT],
        }


class StatsView(APIView):
    """Counts are cached; `served_at` is always the current time."""

    def get(self, request):
        counts, _, hit = cached("stats", self.counts, tags=[Tag.PORTFOLIO, Tag.BOOKING])
        return Response(
            {**counts, "served_at": timezone.now().replace(microsecond=0)},
            headers={"X-Cache": "HIT" if hit else "MISS", "Cache-Control": "no-store"},
        )

    @staticmethod
    def counts() -> dict:
        profile = Profile.objects.first()
        return {
            "projects": Project.objects.count(),
            "in_production": Project.objects.filter(status=Project.Status.PRODUCTION).count(),
            "cloud_labs": Lab.objects.count(),
            "certifications": Certification.objects.count(),
            "skills": sum(len(g.skill_list) for g in SkillGroup.objects.all()),
            "meeting_types": MeetingType.objects.filter(is_active=True).count(),
            "open_to_work": bool(profile and profile.available_for_work),
        }
