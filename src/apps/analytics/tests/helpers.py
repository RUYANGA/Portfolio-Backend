"""Shared test data and a staff-signed-in test case for the analytics tests."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.analytics.models import Hit

KEY = "test-analytics-key"
AN_HOUR = timedelta(hours=1)
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)


class ReportCase(TestCase):
    """Signs in as staff; helpers to add hits and fetch the report."""

    def setUp(self):
        get_user_model().objects.create_superuser("owner", "o@example.com", "owner-pass-123")
        res = self.client.post(
            "/api/admin/auth/login/",
            {"username": "owner", "password": "owner-pass-123"},
            content_type="application/json",
        )
        self.token = f"Token {res.json()['token']}"

    def hit(self, ago=AN_HOUR, **fields):
        defaults = {"path": "/", "visitor": "v1", "session": "s1", "country": "RW", "device": "Desktop"}
        return Hit.objects.create(created_at=timezone.now() - ago, **{**defaults, **fields})

    def report(self, query="?days=7&tz=Africa/Kigali"):
        return self.client.get(f"/api/admin/analytics/{query}", HTTP_AUTHORIZATION=self.token)
