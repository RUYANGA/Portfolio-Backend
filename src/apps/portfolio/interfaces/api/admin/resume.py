"""
Dashboard CV builder, under /api/admin/resume/ (staff token required).

GET   resume/                            the draft, what the site shows now, and recent versions
PUT   resume/            {content}       save the draft (doesn't change the site)
POST  resume/preview/    {content}       the draft as a PDF, for the live preview
POST  resume/publish/    {content, note} save, render and make it the site's CV (a new version)
POST  resume/upload/     file, note      (multipart) a PDF from your computer becomes the site's CV
POST  resume/versions/<n>/publish/       make an earlier version the site's CV again
POST  resume/versions/<n>/restore/       load a published version back into the draft
GET   resume/import/                     a draft built from the portfolio (to refill sections)

Built and uploaded CVs share one numbered history, and every file in it is kept.
"""

import re

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max
from django.http import HttpResponse
from rest_framework import exceptions
from rest_framework.response import Response

from apps.portfolio.models import Profile, Resume, ResumeVersion
from apps.portfolio.services.media import absolute
from apps.portfolio.services.resume_content import clean_content, first_draft, from_portfolio
from apps.portfolio.services.resume_pdf import render
from apps.portfolio.services.resume_upload import max_upload_bytes, validate_pdf

from .auth import AdminAPIView

RECENT_VERSIONS = 20


def content_from(request) -> dict:
    data = request.data if isinstance(request.data, dict) else {}
    try:
        return clean_content(data.get("content"))
    except ValidationError as exc:
        raise exceptions.ValidationError({"detail": " ".join(exc.messages)})


def file_name(name: str) -> str:
    """ "Merci Ruyanga" -> "Merci_Ruyanga_CV.pdf", like the original upload."""
    safe = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "CV"
    return f"{safe}_CV.pdf"


def payload(request) -> dict:
    resume = Resume.objects.first()
    profile = Profile.objects.first()
    versions = list(ResumeVersion.objects.all()[:RECENT_VERSIONS])
    live_name = profile.cv_file.name if profile and profile.cv_file else ""
    live_version = ResumeVersion.objects.filter(file=live_name).first() if live_name else None
    # The draft is "unpublished" until it matches the last CV built here; uploads don't count.
    last_built = ResumeVersion.objects.filter(source=ResumeVersion.BUILDER).first()
    content = resume.content if resume and resume.content else first_draft()
    if live_version:
        source = live_version.source
    else:
        # "file": a PDF attached outside the history (the seed, or Django admin); "none": no CV.
        source = "file" if live_name else "none"
    return {
        "content": content,
        "saved_at": resume.updated_at if resume else None,
        "unpublished": last_built is None or last_built.content != content,
        "live": {
            "source": source,
            "version": live_version.number if live_version else None,
            "url": absolute(request, profile.cv_file) if profile else None,
        },
        "upload_limit": max_upload_bytes(),
        "versions": [
            {
                "number": v.number,
                "source": v.source,
                "note": v.note,
                "original_name": v.original_name,
                "size": v.size,
                "created_at": v.created_at,
                "url": absolute(request, v.file),
                "live": live_version is not None and v.pk == live_version.pk,
            }
            for v in versions
        ],
    }


def require_profile() -> Profile:
    profile = Profile.objects.first()
    if profile is None:
        raise exceptions.ValidationError({"detail": "Create your profile first."})
    return profile


def note_from(request) -> str:
    return str((request.data or {}).get("note") or "").strip()[:200]


def next_number() -> int:
    return (ResumeVersion.objects.aggregate(top=Max("number"))["top"] or 0) + 1


def make_live(profile: Profile, version: ResumeVersion) -> None:
    # The site's CV is this version's file; earlier files stay available in the history.
    profile.cv_file.name = version.file.name
    profile.save(update_fields=["cv_file", "updated_at"])


class ResumeView(AdminAPIView):
    def get(self, request):
        return Response(payload(request))

    def put(self, request):
        content = content_from(request)
        resume = Resume.objects.first() or Resume()
        resume.content = content
        resume.save()
        return Response(payload(request))


class ResumePreviewView(AdminAPIView):
    def post(self, request):
        pdf = render(content_from(request))
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = 'inline; filename="preview.pdf"'
        response["Cache-Control"] = "no-store"
        return response


class ResumePublishView(AdminAPIView):
    def post(self, request):
        content = content_from(request)
        profile = require_profile()
        note = note_from(request)
        pdf = render(content)
        with transaction.atomic():
            resume = Resume.objects.select_for_update().first() or Resume()
            resume.content = content
            resume.save()
            version = ResumeVersion(number=next_number(), content=content, note=note)
            version.file.save(file_name(content["basics"]["name"]), ContentFile(pdf), save=False)
            version.save()
            make_live(profile, version)
        return Response(payload(request), status=201)


class ResumeUploadView(AdminAPIView):
    """A CV made elsewhere (Word, Canva, LaTeX…), uploaded as a PDF from the owner's computer."""

    def post(self, request):
        profile = require_profile()
        try:
            upload = validate_pdf(request.FILES.get("file"))
        except ValidationError as exc:
            raise exceptions.ValidationError({"file": " ".join(exc.messages)})
        note = note_from(request)
        original = (upload.name or "CV.pdf").rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:255]
        with transaction.atomic():
            # Lock the draft row so two publishes can't take the same version number.
            Resume.objects.select_for_update().first()
            version = ResumeVersion(
                number=next_number(),
                source=ResumeVersion.UPLOAD,
                original_name=original,
                size=upload.size,
                note=note,
            )
            # Visitors download it as Name_CV.pdf, whatever it was called on the computer.
            version.file.save(file_name(profile.name), upload, save=False)
            version.save()
            make_live(profile, version)
        return Response(payload(request), status=201)


class ResumeVersionPublishView(AdminAPIView):
    """Switch the site back (or forward) to any version in the history."""

    def post(self, request, number: int):
        version = ResumeVersion.objects.filter(number=number).first()
        if version is None:
            raise exceptions.NotFound("That version doesn't exist.")
        if not version.file or not version.file.storage.exists(version.file.name):
            raise exceptions.ValidationError({"detail": "That version's PDF is missing, so it can't go live."})
        make_live(require_profile(), version)
        return Response(payload(request))


class ResumeRestoreView(AdminAPIView):
    def post(self, request, number: int):
        version = ResumeVersion.objects.filter(number=number).first()
        if version is None:
            raise exceptions.NotFound("That version doesn't exist.")
        if version.source == ResumeVersion.UPLOAD:
            raise exceptions.ValidationError(
                {"detail": "Uploaded PDFs can't be edited here. Use “Make live” to show it on the site again."}
            )
        resume = Resume.objects.first() or Resume()
        resume.content = version.content
        resume.save()
        return Response(payload(request))


class ResumeImportView(AdminAPIView):
    def get(self, request):
        return Response({"content": from_portfolio()})
