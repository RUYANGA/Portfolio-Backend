"""
Invalidate cached API responses.

    manage.py clear_cache                    invalidate every tag (portfolio, booking, analytics)
    manage.py clear_cache portfolio booking  only these
    manage.py clear_cache --flush            empty the whole cache, rate-limit counters included

Invalidation bumps tag versions, so it is instant, safe on a shared Redis, and leaves rate limits
and calendar feeds alone. Use --flush only to start completely clean.
"""

from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError

from apps.caching import Tag, invalidate


class Command(BaseCommand):
    help = "Invalidate cached API responses (by tag), or flush the whole cache."

    def add_arguments(self, parser):
        parser.add_argument("tags", nargs="*", metavar="tag", help=f"one of: {', '.join(Tag.ALL)} (default: all)")
        parser.add_argument("--flush", action="store_true", help="Empty the entire cache, rate limits included.")

    def handle(self, *args, **options):
        if options["flush"]:
            cache.clear()
            self.stdout.write(self.style.SUCCESS("Cache flushed."))
            return
        tags = options["tags"] or list(Tag.ALL)
        unknown = set(tags) - set(Tag.ALL)
        if unknown:
            raise CommandError(f"Unknown tag: {', '.join(sorted(unknown))}. Choose from {', '.join(Tag.ALL)}.")
        invalidate(*tags)
        self.stdout.write(self.style.SUCCESS(f"Invalidated: {', '.join(tags)}"))
