import hashlib
import logging
from datetime import timedelta

from django.http import HttpResponse, JsonResponse
from django.utils import timezone

from apps.portfolio.models import AdminMutationReceipt

logger = logging.getLogger(__name__)

MUTATIONS = {"POST", "PUT", "PATCH", "DELETE"}
SENSITIVE = ("/auth/", "/analytics/", "/preview", "/visit")


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class AdminIdempotencyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/api/admin/") or request.method not in MUTATIONS:
            return self.get_response(request)
        if any(part in request.path for part in SENSITIVE):
            return self.get_response(request)
        if request.content_type and request.content_type.startswith("multipart/"):
            return self.get_response(request)

        key = request.META.get("HTTP_IDEMPOTENCY_KEY", "").strip()
        if not key or len(key) > 80:
            return self.get_response(request)

        try:
            body_hash = _digest(request.body.decode("utf-8", "replace"))
            token_hash = _digest(request.META.get("HTTP_AUTHORIZATION", ""))
            path = request.get_full_path()
            receipt = AdminMutationReceipt.objects.filter(key=key).first()
        except Exception:
            logger.warning("Could not read admin idempotency receipt", exc_info=True)
            return self.get_response(request)

        if receipt:
            same = (
                receipt.token_hash == token_hash
                and receipt.method == request.method
                and receipt.path == path
                and receipt.body_hash == body_hash
            )
            if not same:
                return JsonResponse(
                    {"detail": "This idempotency key was already used for a different request."},
                    status=409,
                )
            return HttpResponse(
                receipt.body or None,
                status=receipt.status,
                content_type="application/json" if receipt.body else None,
            )

        response = self.get_response(request)
        try:
            can_store = (
                200 <= response.status_code < 400
                and not getattr(response, "streaming", False)
                and hasattr(response, "content")
            )
            if can_store:
                AdminMutationReceipt.objects.filter(created_at__lt=timezone.now() - timedelta(days=7)).delete()
                AdminMutationReceipt.objects.create(
                    key=key,
                    token_hash=token_hash,
                    method=request.method,
                    path=path,
                    body_hash=body_hash,
                    status=response.status_code,
                    body=response.content.decode("utf-8", "replace") if response.content else "",
                )
        except Exception:
            logger.warning("Could not store admin idempotency receipt", exc_info=True)
        return response
