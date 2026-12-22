"""Remembers admin write requests so a retried request isn't applied twice."""

from django.db import models


class AdminMutationReceipt(models.Model):
    """A replay-safe record of an admin write sent with an Idempotency-Key."""

    key = models.CharField(max_length=80, unique=True)
    token_hash = models.CharField(max_length=64)
    method = models.CharField(max_length=8)
    path = models.CharField(max_length=255)
    body_hash = models.CharField(max_length=64)
    status = models.PositiveSmallIntegerField()
    body = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.key
