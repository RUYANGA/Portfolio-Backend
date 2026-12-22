"""
Visitor analytics.

POST /api/analytics/collect/   called by the Next.js site's server (never by browsers directly), with
                               the shared ANALYTICS_KEY. It forwards the visitor's IP, browser and the
                               country/city that Vercel works out from the IP.
GET  /api/admin/analytics/     the dashboard report (?days=1..365&tz=Area/City&country=…), staff token
                               required. Built in services/report.py.
"""

import hmac
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.db.models import Value
from django.db.models.functions import Greatest
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.analytics.exceptions import InvalidHit
from apps.analytics.models import Hit
from apps.analytics.services import live, report
from apps.analytics.services.collect import (
    BOT,
    MAX_DURATION,
    check_kind,
    clean_path,
    parse_user_agent,
    referrer_host,
    text,
    visitor_hash,
)
from apps.portfolio.interfaces.api.admin.auth import AdminAPIView


class CollectView(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    def post(self, request):
        key = settings.ANALYTICS_KEY
        if not key and not settings.DEBUG:
            return Response({"detail": "Analytics isn't configured."}, status=503)
        if key and not hmac.compare_digest(request.headers.get("X-Analytics-Key", ""), key):
            return Response({"detail": "Invalid analytics key."}, status=403)

        data = request.data if isinstance(request.data, dict) else {}
        kind = data.get("type", "view")

        if kind in ("ping", "leave"):
            # ping: every 15 s while the page is on screen, so live visitors and time on page are exact
            # even when the final "leave" never arrives (phones often drop it).
            # leave: the visitor hid the tab or moved on; they stop counting as live straight away.
            try:
                seconds = min(MAX_DURATION, max(0, int(data.get("seconds", 0))))
                scroll = min(100, max(0, int(data.get("scroll", 0))))
                hit_id = int(data.get("id", 0))
            except (TypeError, ValueError):
                return Response(status=400)
            now = timezone.now()
            updated = Hit.objects.filter(id=hit_id, session=text(data.get("session"), 32), kind=Hit.Kind.VIEW).update(
                duration=Greatest("duration", Value(seconds)),
                scroll=Greatest("scroll", Value(scroll)),
                last_seen=now if kind == "ping" else now - report.LIVE_WINDOW,
            )
            if updated and kind == "leave":
                live.publish({"type": "leave", "id": hit_id})
            return Response(status=204)

        ua = text(data.get("ua"), 400)
        if not ua or BOT.search(ua):
            return Response(status=204)
        try:
            check_kind(kind, data.get("name"))
        except InvalidHit as error:
            return Response({"detail": str(error)}, status=400)

        country = text(data.get("country"), 2).upper()
        device, browser, os_name = parse_user_agent(ua)
        now = timezone.now()
        hit = Hit.objects.create(
            created_at=now,
            kind=kind,
            name=text(data.get("name"), 40) if kind == "event" else "",
            target=text(data.get("target"), 120) if kind == "event" else "",
            returning=data.get("returning") is True,
            path=clean_path(data.get("path")),
            referrer=referrer_host(data.get("referrer")),
            source=text(data.get("source"), 60).lower(),
            country=country if re.fullmatch(r"[A-Z]{2}", country) and country not in ("XX", "T1") else "",
            region=text(data.get("region"), 64),
            city=text(data.get("city"), 80),
            device=device,
            browser=browser,
            os=os_name,
            language=text(data.get("language"), 8).split("-")[0].lower(),
            visitor=visitor_hash(text(data.get("ip"), 64), ua, now.date()),
            session=text(data.get("session"), 32),
            last_seen=now if kind == "view" else None,
        )
        live.publish(
            {
                "type": kind,
                "id": hit.id,
                "at": now.isoformat(),
                "path": hit.path,
                "name": hit.name,
                "target": hit.target,
                "country": hit.country,
                "city": hit.city,
                "device": hit.device,
                "browser": hit.browser,
                "source": hit.source or hit.referrer,
                "returning": hit.returning,
            }
        )
        return Response({"id": hit.id}, status=201)


# ---------- reporting ----------


class LiveTicketView(AdminAPIView):
    """A one-minute ticket for the dashboard's live WebSocket, and where to connect."""

    def get(self, request):
        return Response({"ticket": live.make_ticket(request.user.pk), "url": live.socket_url(request)})


class AnalyticsReportView(AdminAPIView):
    def get(self, request):
        try:
            days = min(365, max(1, int(request.query_params.get("days", 30))))
        except ValueError:
            days = 30
        try:
            tz = ZoneInfo(request.query_params.get("tz") or settings.TIME_ZONE)
        except (ZoneInfoNotFoundError, ValueError):
            tz = ZoneInfo(settings.TIME_ZONE)
        filters = {
            name: str(request.query_params[name])[:200] for name in report.FILTERS if request.query_params.get(name)
        }
        return Response(report.build(days, tz, filters))
