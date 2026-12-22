"""The kinds of meeting visitors choose from."""

from django.core.exceptions import ValidationError
from django.db import models


class MeetingType(models.Model):
    """A kind of meeting visitors can book, e.g. a 30-minute intro call."""

    title = models.CharField(max_length=80)
    slug = models.SlugField(unique=True)
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    description = models.CharField(max_length=240, blank=True)
    is_active = models.BooleanField(default=True, help_text="Only active types are offered.")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def clean(self):
        if not 10 <= self.duration_minutes <= 240:
            raise ValidationError({"duration_minutes": "Choose between 10 and 240 minutes."})

    def __str__(self):
        return f"{self.title} ({self.duration_minutes} min)"
