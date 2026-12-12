"""Test runner: every test starts with an empty cache, like it starts with an empty database."""

import unittest

from django.core.cache import caches
from django.test.runner import DiscoverRunner


class CacheIsolatedRunner(DiscoverRunner):
    def get_resultclass(self):
        base = super().get_resultclass() or unittest.TextTestResult

        class Result(base):  # type: ignore[valid-type,misc]
            def startTest(self, test):
                for cache in caches.all(initialized_only=True):
                    cache.clear()
                super().startTest(test)

        return Result
