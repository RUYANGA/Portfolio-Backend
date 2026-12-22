"""Helpers shared by the portfolio models: ordering and splitting text fields."""

from django.db import models


def split_lines(value):
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


def split_commas(value):
    return [item.strip() for item in (value or "").split(",") if item.strip()]


class Ordered(models.Model):
    order = models.PositiveIntegerField(default=0, help_text="Lower numbers appear first.")

    class Meta:
        abstract = True
        ordering = ["order", "id"]
