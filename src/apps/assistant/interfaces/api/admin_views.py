"""
Dashboard endpoints for the AI assistant's chat logs, under /api/admin/assistant/ (staff token).

summary/                    GET     totals, questions per day, top 5 countries   ?days=1..365 (default 30)
conversations/              GET     conversations, newest first    ?days= &q=text &outcome=issues|<outcome>
                                                                   &country=<ISO code or name> &page=
                            DELETE  delete every chat log (all time); returns {"deleted": n}
conversations/<key>/        GET     every question and answer of one conversation
                            DELETE  delete that conversation

A conversation is every question sent from one chat session. Logs without a session id are their
own conversation, keyed "log.<id>" (a dot never appears in session ids). Locations are the
approximate city and country the site's host derives from the visitor's connection (no IP).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.db.models import Avg, Count, Q, QuerySet, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response

from apps.assistant.models import ChatLog
from apps.portfolio.api.admin.auth import AdminAPIView

PAGE_SIZE = 25
TOP_COUNTRIES = 5
ISSUES = [ChatLog.Outcome.DECLINED, ChatLog.Outcome.TRUNCATED, ChatLog.Outcome.ERROR]


def days_param(request: Request) -> int:
    try:
        return min(max(int(request.query_params.get("days", 30)), 1), 365)
    except ValueError:
        return 30


def since(days: int) -> Any:
    return timezone.now() - timedelta(days=days)


def key_of(log: ChatLog) -> str:
    return log.session_id or f"log.{log.pk}"


def logs_for(key: str) -> QuerySet[ChatLog]:
    if key.startswith("log."):
        pk = key[4:]
        return ChatLog.objects.filter(pk=int(pk) if pk.isdigit() else -1, session_id="")
    return ChatLog.objects.filter(session_id=key)


def exchange(log: ChatLog) -> dict[str, Any]:
    return {
        "id": log.pk,
        "question": log.question,
        "answer": log.answer,
        "outcome": log.outcome,
        "model": log.model,
        "input_tokens": log.input_tokens,
        "output_tokens": log.output_tokens,
        "duration_ms": log.duration_ms,
        "created_at": log.created_at,
        **location(log),
    }


def location(log: ChatLog | None) -> dict[str, str]:
    return {
        "country_code": log.country_code if log else "",
        "country": log.country if log else "",
        "city": log.city if log else "",
    }


def conversation(key: str, logs: list[ChatLog]) -> dict[str, Any]:
    """Summary of one conversation; `logs` oldest first."""
    outcomes = [log.outcome for log in logs]
    return {
        "key": key,
        "first_question": logs[0].question,
        "last_question": logs[-1].question,
        "questions": len(logs),
        "issues": sum(o in ISSUES for o in outcomes),
        "outcome": next((o for o in (ChatLog.Outcome.ERROR, *ISSUES) if o in outcomes), ChatLog.Outcome.ANSWERED),
        "started_at": logs[0].created_at,
        "last_at": logs[-1].created_at,
        # Where the chat came from: the latest question that has a location.
        **location(next((log for log in reversed(logs) if log.country or log.city), None)),
    }


class SummaryView(AdminAPIView):
    def get(self, request: Request) -> Response:
        days = days_param(request)
        logs = ChatLog.objects.filter(created_at__gte=since(days))
        totals = logs.aggregate(
            questions=Count("id"),
            answered=Count("id", filter=Q(outcome=ChatLog.Outcome.ANSWERED)),
            declined=Count("id", filter=Q(outcome=ChatLog.Outcome.DECLINED)),
            truncated=Count("id", filter=Q(outcome=ChatLog.Outcome.TRUNCATED)),
            errors=Count("id", filter=Q(outcome=ChatLog.Outcome.ERROR)),
            avg_duration_ms=Avg("duration_ms"),
            input_tokens=Sum("input_tokens"),
            output_tokens=Sum("output_tokens"),
        )
        sessions = logs.exclude(session_id="").values("session_id").distinct().count()
        totals["conversations"] = sessions + logs.filter(session_id="").count()
        totals["avg_duration_ms"] = round(totals["avg_duration_ms"] or 0)
        totals["input_tokens"] = totals["input_tokens"] or 0
        totals["output_tokens"] = totals["output_tokens"] or 0
        counts = {
            row["day"]: row["questions"]
            for row in logs.annotate(day=TruncDate("created_at", tzinfo=timezone.get_current_timezone()))
            .values("day")
            .annotate(questions=Count("id"))
        }
        today = timezone.localdate()
        # Every day of the period, oldest first, with 0 for quiet days so the chart keeps its scale.
        countries = (
            # Chats sent without a country code (older widgets) still count, by country name.
            logs.exclude(country_code="", country="")
            .values("country_code", "country")
            .annotate(questions=Count("id"))
            .order_by("-questions", "country")[:TOP_COUNTRIES]
        )
        per_day = [
            {"day": day, "questions": counts.get(day, 0)}
            for day in (today - timedelta(days=offset) for offset in range(days - 1, -1, -1))
        ]
        return Response({"days": days, **totals, "per_day": per_day, "countries": list(countries)})


class ConversationListView(AdminAPIView):
    def get(self, request: Request) -> Response:
        logs = ChatLog.objects.filter(created_at__gte=since(days_param(request)))
        if text := request.query_params.get("q", "").strip()[:200]:
            logs = logs.filter(Q(question__icontains=text) | Q(answer__icontains=text))
        outcome = request.query_params.get("outcome", "")
        if outcome == "issues":
            logs = logs.filter(outcome__in=ISSUES)
        elif outcome in ChatLog.Outcome.values:
            logs = logs.filter(outcome=outcome)
        country = request.query_params.get("country", "").strip()[:60]
        if len(country) == 2:  # an ISO code
            logs = logs.filter(country_code=country.upper())
        elif country:  # a country name, for chats logged without a code
            logs = logs.filter(country__iexact=country)

        # Conversations in order of their latest matching question, newest first.
        keys: list[str] = []
        seen: set[str] = set()
        for pk, session_id in logs.order_by("-created_at").values_list("pk", "session_id")[:20000]:
            key = session_id or f"log.{pk}"
            if key not in seen:
                seen.add(key)
                keys.append(key)

        try:
            page = max(int(request.query_params.get("page", 1)), 1)
        except ValueError:
            page = 1
        page_keys = keys[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
        sessions = [k for k in page_keys if not k.startswith("log.")]
        singles = [int(k[4:]) for k in page_keys if k.startswith("log.")]
        grouped: dict[str, list[ChatLog]] = {}
        for log in ChatLog.objects.filter(Q(session_id__in=sessions) | Q(pk__in=singles, session_id="")).order_by(
            "created_at"
        ):
            grouped.setdefault(key_of(log), []).append(log)
        results = [conversation(k, grouped[k]) for k in page_keys if k in grouped]
        return Response({"count": len(keys), "page": page, "page_size": PAGE_SIZE, "results": results})

    def delete(self, request: Request) -> Response:
        deleted, _ = ChatLog.objects.all().delete()
        return Response({"deleted": deleted})


class ConversationDetailView(AdminAPIView):
    def get(self, request: Request, key: str) -> Response:
        logs = list(logs_for(key).order_by("created_at"))
        if not logs:
            raise NotFound("This conversation no longer exists.")
        return Response({**conversation(key, logs), "exchanges": [exchange(log) for log in logs]})

    def delete(self, request: Request, key: str) -> Response:
        deleted, _ = logs_for(key).delete()
        if not deleted:
            raise NotFound("This conversation no longer exists.")
        return Response(status=status.HTTP_204_NO_CONTENT)
