"""The contact form: subjects visitors pick from and the messages they send."""

from django.db import models

from .base import Ordered


class ContactSubject(Ordered):
    """A subject visitors pick from in the contact form, so messages arrive already sorted."""

    label = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True, help_text="Only active subjects are offered on the site.")

    class Meta(Ordered.Meta):
        pass

    def __str__(self):
        return self.label


class ContactMessage(models.Model):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=160, blank=True)
    message = models.TextField(max_length=5000)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name}: {self.subject or self.message[:40]}"
