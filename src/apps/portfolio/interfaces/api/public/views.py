"""Public API: portfolio content, contact form, health check."""

import logging
import os

from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.caching import Tag, cached_response
from apps.portfolio.models import (
    Certification,
    ContactSubject,
    Education,
    Experience,
    Lab,
    Profile,
    Project,
    SkillGroup,
)
from apps.portfolio.services.emails import contact_notification

from .serializers import (
    CertificationSerializer,
    ContactMessageSerializer,
    EducationSerializer,
    ExperienceSerializer,
    LabSerializer,
    ProfileSerializer,
    ProjectSerializer,
    SkillGroupSerializer,
)

logger = logging.getLogger(__name__)


class PortfolioView(APIView):
    """Everything the homepage needs, in one request. Cached until the content changes."""

    def get(self, request):
        return cached_response("portfolio", request, lambda: self.build(request), tags=[Tag.PORTFOLIO])

    @staticmethod
    def build(request) -> dict:
        ctx = {"request": request}
        profile = Profile.objects.prefetch_related("socials").first()
        return {
            "profile": ProfileSerializer(profile, context=ctx).data if profile else None,
            "skill_groups": SkillGroupSerializer(SkillGroup.objects.all(), many=True).data,
            "experiences": ExperienceSerializer(Experience.objects.all(), many=True).data,
            "projects": ProjectSerializer(Project.objects.all(), many=True, context=ctx).data,
            "labs": LabSerializer(Lab.objects.all(), many=True, context=ctx).data,
            "education": EducationSerializer(Education.objects.all(), many=True).data,
            "certifications": CertificationSerializer(Certification.objects.all(), many=True, context=ctx).data,
            "contact_subjects": list(ContactSubject.objects.filter(is_active=True).values_list("label", flat=True)),
        }


class ProfileView(APIView):
    """Small payload used by the live API panel in the hero."""

    def get(self, request):
        return cached_response("profile", request, lambda: self.build(request), tags=[Tag.PORTFOLIO])

    @staticmethod
    def build(request) -> dict:
        profile = get_object_or_404(Profile.objects.prefetch_related("socials"))
        data = ProfileSerializer(profile, context={"request": request}).data
        first_group = SkillGroup.objects.first()
        return {
            "name": data["name"],
            "title": data["title"],
            "location": data["location"],
            "available_for_work": data["available_for_work"],
            "systems_in_production": Project.objects.filter(status=Project.Status.PRODUCTION).count(),
            "stack": first_group.skill_list[:6] if first_group else [],
        }


class ProjectDetailView(APIView):
    def get(self, request, slug):
        return cached_response("project", request, lambda: self.build(request, slug), tags=[Tag.PORTFOLIO], vary=[slug])

    @staticmethod
    def build(request, slug) -> dict:
        project = get_object_or_404(Project, slug=slug)
        return ProjectSerializer(project, context={"request": request}).data


class ContactView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "contact"

    def post(self, request):
        serializer = ContactMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = serializer.save()

        notify = settings.CONTACT_NOTIFY_EMAIL or (Profile.objects.values_list("email", flat=True).first())
        if notify:
            try:
                contact_notification(message, notify).send()
            except Exception:  # The message is already saved; email is a bonus.
                logger.exception("Contact notification email failed")

        return Response({"detail": "Message sent."}, status=status.HTTP_201_CREATED)


def media_storage() -> dict[str, bool]:
    """Whether uploads survive a redeploy (MEDIA_ROOT is its own mount) and can be written."""
    root = str(settings.MEDIA_ROOT)
    try:
        with open("/proc/mounts", encoding="utf-8") as mounts:
            persistent = any(line.split()[1] == root for line in mounts if len(line.split()) > 1)
    except OSError:
        persistent = False
    return {"persistent": persistent, "writable": os.access(root, os.W_OK)}


def cache_status() -> str:
    """
    "ok" when Redis answers, "unavailable" when it doesn't, "local" when no Redis is configured.
    A Redis outage doesn't make the API unhealthy: it keeps serving from the database.
    """
    if not settings.REDIS_URL:
        return "local"
    try:
        from django_redis import get_redis_connection

        get_redis_connection("default").ping()
    except Exception:  # noqa: BLE001 - any Redis failure means unavailable
        logger.warning("Redis health check failed", exc_info=True)
        return "unavailable"
    return "ok"


class HealthView(APIView):
    """
    Liveness/readiness probe for Docker and uptime monitors: checks the database and the cache.
    `version` is the commit the running image was built from, to confirm a deploy picked it up.
    """

    def get(self, request):
        from django.db import connection

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except Exception:  # noqa: BLE001 - any DB failure means not ready
            return Response({"status": "error", "database": "unreachable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(
            {
                "status": "ok",
                "version": os.getenv("APP_VERSION", "dev")[:12],
                "cache": cache_status(),
                "media": media_storage(),
            }
        )
