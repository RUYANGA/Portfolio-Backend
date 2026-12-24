"""
What the assistant knows: the portfolio content, read from the database and written as compact
Markdown. Nothing about Merci is hardcoded here; edits in the dashboard reach the assistant as
soon as the cache is invalidated (any save of portfolio or booking content does that).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from django.conf import settings
from django.http import HttpRequest

from apps.assistant.constants import CONTEXT_CACHE_NAME, SITE_LINKS
from apps.booking.models import BookingSettings, MeetingType
from apps.caching import Tag, cached
from apps.portfolio.models import (
    Certification,
    ContactSubject,
    Education,
    Experience,
    Lab,
    Profile,
    Project,
    SkillGroup,
    split_commas,
    split_lines,
)
from apps.portfolio.services.media import absolute


def portfolio_context(request: HttpRequest | None = None) -> str:
    """The Markdown context, cached until portfolio or booking content changes."""
    text, _etag, _hit = cached(
        CONTEXT_CACHE_NAME,
        lambda: build_context(request),
        tags=[Tag.PORTFOLIO, Tag.BOOKING],
        request=request,
        ttl=settings.ASSISTANT_CONTEXT_TTL,
    )
    return str(text)


def first_name(profile: Profile | None) -> str:
    return profile.name.split()[0] if profile and profile.name else "the site owner"


def highlighted_projects(limit: int = 3) -> list[str]:
    """Names of a few projects to suggest, featured ones first, in the site's order."""
    projects = Project.objects.order_by("-featured", "order", "id").values_list("title", flat=True)
    return list(projects[:limit])


def _line(label: str, value: Any) -> str | None:
    return f"- {label}: {value}" if value not in (None, "", []) else None


def _join(items: Iterable[str]) -> str:
    return ", ".join(i for i in items if i)


def _section(title: str, lines: Iterable[str | None]) -> str:
    body = "\n".join(line for line in lines if line)
    return f"## {title}\n{body}" if body else ""


def build_context(request: HttpRequest | None = None) -> str:
    profile = Profile.objects.prefetch_related("socials").first()
    parts = [
        _profile(profile, request),
        _experience(),
        _projects(),
        _labs(),
        _skills(),
        _education(),
        _certifications(),
        _contact_and_booking(profile),
        _section("Site links", (f"- {label}: {url}" for label, url in SITE_LINKS.items())),
    ]
    return "\n\n".join(p for p in parts if p).strip()


def _profile(profile: Profile | None, request: HttpRequest | None) -> str:
    if profile is None:
        return ""
    if profile.available_for_work:
        availability = (
            f"Open to new opportunities ({profile.availability_text})"
            if profile.availability_text
            else "Open to new opportunities"
        )
    else:
        availability = "Not currently looking for new opportunities"
    years = f"{profile.years_experience}+ years" if profile.years_experience else None
    return _section(
        "Profile",
        [
            _line("Name", profile.name),
            _line("Title", profile.title),
            _line("Location", profile.location),
            _line("Headline", profile.headline),
            _line("Summary", profile.summary),
            _line("About", profile.about),
            _line("Professional experience", years),
            _line("Availability", availability),
            _line("CV (PDF)", absolute(request, profile.cv_file)),
        ],
    )


def _experience() -> str:
    blocks = []
    for job in Experience.objects.all():
        head = f"### {job.role} at {job.company} ({job.period}{', current role' if job.is_current else ''})"
        lines = [
            head,
            _line("Location", job.location),
            _line("Summary", job.summary),
            _line("Technologies", _join(split_commas(job.technologies))),
            *(f"- {h}" for h in split_lines(job.highlights)),
        ]
        blocks.append("\n".join(line for line in lines if line))
    return "## Work experience\n" + "\n\n".join(blocks) if blocks else ""


def _projects() -> str:
    blocks = []
    for project in Project.objects.all():
        lines = [
            f"### {project.title} ({project.get_status_display()}{', featured' if project.featured else ''})",
            _line("Page on this site", f"/projects/{project.slug}"),
            _line("Tagline", project.tagline),
            _line("Description", project.description),
            _line("Problem", project.problem),
            _line("Approach and contribution", project.approach),
            _line("Stack", _join(split_commas(project.stack))),
            _line("Live URL", project.url),
            _line("Source code", project.repo_url),
        ]
        blocks.append("\n".join(line for line in lines if line))
    return "## Projects (production systems built for real users)\n" + "\n\n".join(blocks) if blocks else ""


def _labs() -> str:
    blocks = []
    for lab in Lab.objects.all():
        about = _join([lab.provider, lab.category, f"completed {lab.completed}" if lab.completed else ""])
        lines = [
            f"### {lab.title} ({about})",
            _line("Summary", lab.summary),
            _line("Services", _join(split_commas(lab.services))),
            *(f"- {h}" for h in split_lines(lab.highlights)),
            _line("Source code", lab.repo_url),
        ]
        blocks.append("\n".join(line for line in lines if line))
    return (
        "## Cloud labs (AWS infrastructure built as code; portfolio and learning projects, not client systems)\n"
        + "\n\n".join(blocks)
        if blocks
        else ""
    )


def _skills() -> str:
    return _section(
        "Skills (as listed by the portfolio owner)",
        (_line(g.name, _join(g.skill_list)) for g in SkillGroup.objects.all()),
    )


def _education() -> str:
    return _section(
        "Education",
        (
            f"- {e.degree}, {e.institution}"
            + (f" ({e.period})" if e.period else "")
            + (f". Coursework: {e.coursework}" if e.coursework else "")
            for e in Education.objects.all()
        ),
    )


def _certifications() -> str:
    lines = []
    for c in Certification.objects.all():
        detail = _join([c.issuer, c.year])
        line = f"- {c.name}" + (f" ({detail})" if detail else "")
        line += f", verify: {c.credential_url}" if c.credential_url else ""
        lines.append(line + (f": {c.description}" if c.description else ""))
    return _section("Certifications", lines)


def _contact_and_booking(profile: Profile | None) -> str:
    booking = BookingSettings.load()
    meetings = MeetingType.objects.filter(is_active=True) if booking.is_enabled else MeetingType.objects.none()
    subjects = list(ContactSubject.objects.filter(is_active=True).values_list("label", flat=True))
    socials = list(profile.socials.all()) if profile else []
    lines = [
        _line("Contact form", "/#contact" + (f" (topics: {_join(subjects)})" if subjects else "")),
        _line("Email", profile.email if profile else None),
        *(f"- {s.label}: {s.url}" for s in socials if not s.url.startswith("mailto:")),
    ]
    if booking.is_enabled:
        lines.append("- Book a video call: /book")
        lines += [
            f"  - {m.title} ({m.duration_minutes} min)" + (f": {m.description}" if m.description else "")
            for m in meetings
        ]
    if profile and profile.phone:
        lines.append(f"- Phone (share only if the visitor explicitly asks for a phone number): {profile.phone}")
    if profile and profile.contact_intro:
        lines.append(_line("Response time and how to reach out", profile.contact_intro))
    return _section("Contact and booking", lines)
