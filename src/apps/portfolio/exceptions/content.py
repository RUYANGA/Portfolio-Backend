"""Errors while reading portfolio content."""

from .base import PortfolioError


class ContentNotFound(PortfolioError):
    """There is nothing to show yet; raised inside a cache build so a 404 is never cached."""
