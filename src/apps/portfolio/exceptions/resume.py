"""Errors in CV content and uploaded CV files.

They are Django ValidationErrors too, so forms, Django admin and the API show their message as is.
"""

from django.core.exceptions import ValidationError

from .base import PortfolioError


class InvalidResume(PortfolioError, ValidationError):
    """The CV content can't be saved: a wrong type, a missing name or text that's too long."""


class InvalidCVUpload(PortfolioError, ValidationError):
    """An uploaded CV isn't a usable PDF: wrong type, empty, too large or broken."""
