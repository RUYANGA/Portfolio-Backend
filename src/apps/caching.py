"""
Application cache: tag-versioned keys, automatic invalidation, and HTTP revalidation.

How it works
------------
Every cached value depends on one or more *tags* (portfolio, booking, analytics). Each tag has a
version number stored in the cache, and a value's key includes the versions of its tags:

    cache:tag:portfolio                         -> 1797101203
    api:portfolio:<host>:portfolio=1797101203   -> {...}

Changing data bumps its tags (one INCR each), so every key built on the old version stops being
read at once; the orphaned entries expire through their TTL. Nothing has to track or delete
individual keys, and it behaves the same on Redis and the in-memory fallback.

Models are linked to tags with `track(Model, Tag.X)` (in each app's AppConfig.ready); their
post_save / post_delete signals then invalidate automatically. QuerySet.update() and
bulk_create() send no signals: code that uses them calls `invalidate(Tag.X)` itself.

Responses
---------
`cached_response()` adds headers so clients and CDNs can revalidate cheaply:
    X-Cache: HIT | MISS      whether the server cache answered
    ETag                     changes whenever the cached entry is rebuilt
    Cache-Control: no-cache  clients may store it, but must revalidate (If-None-Match -> 304)
so edits still show up on the very next request.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable, Iterable
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Model
from django.db.models.signals import post_delete, post_save
from rest_framework import status
from rest_framework.response import Response

logger = logging.getLogger(__name__)


class Tag:
    PORTFOLIO = "portfolio"  # profile, projects, labs, skills… (public site content)
    BOOKING = "booking"  # booking settings, meeting types, bookings (availability)
    ANALYTICS = "analytics"  # visitor-analytics report history

    ALL = (PORTFOLIO, BOOKING, ANALYTICS)


# Version keys never expire. Redis runs with volatile-lru, which only evicts keys that have a TTL.
_VERSION_TTL = None


def _version_key(tag: str) -> str:
    return f"cache:tag:{tag}"


def _initial_version() -> int:
    # Clock-based: if a version key is ever lost (flush, restart), it can't come back as a number
    # that older, still-cached entries were stored under.
    return time.time_ns() // 1000


def versions(tags: Iterable[str]) -> dict[str, int]:
    """Current version of each tag, in one round trip (creating any that are missing)."""
    tags = sorted(set(tags))
    found = cache.get_many([_version_key(t) for t in tags])
    result = {}
    for tag in tags:
        value = found.get(_version_key(tag))
        if value is None:
            # add() is atomic, so racing workers all settle on the same value.
            cache.add(_version_key(tag), _initial_version(), _VERSION_TTL)
            value = cache.get(_version_key(tag)) or _initial_version()
        result[tag] = int(value)
    return result


def invalidate(*tags: str) -> None:
    """
    Make every cached value that depends on these tags stale.

    Bumps now, and again once the surrounding transaction commits: a request served while the
    transaction was still open could otherwise cache the old data under the new version.
    """
    tags = tags or Tag.ALL
    _bump(tags)
    transaction.on_commit(lambda: _bump(tags))


def _bump(tags: Iterable[str]) -> None:
    for tag in tags:
        try:
            cache.incr(_version_key(tag))
        except ValueError:  # no version yet: nothing cached under this tag
            cache.add(_version_key(tag), _initial_version(), _VERSION_TTL)
    logger.debug("Cache invalidated: %s", ", ".join(tags))


def make_key(name: str, tags: Iterable[str], request=None, vary: Iterable[Any] = ()) -> str:
    """
    Build a key from a name, the tags' current versions and anything else the value varies on.

    Responses contain absolute media URLs; without PUBLIC_URL those come from the request's host,
    so the host is part of the key.
    """
    host = "" if settings.PUBLIC_URL or request is None else request.get_host()
    parts = [name, host, *(str(v) for v in vary)]
    parts += [f"{tag}={version}" for tag, version in versions(tags).items()]
    key = ":".join(parts)
    # Memcached-style limits and odd characters: hash long or user-supplied keys.
    if len(key) > 200 or any(c.isspace() for c in key):
        key = f"{name}:{hashlib.sha256(key.encode()).hexdigest()}"
    return f"api:{key}"


def default_ttl() -> int:
    return settings.API_CACHE_TTL


def cached(
    name: str,
    build: Callable[[], Any],
    *,
    tags: Iterable[str],
    request=None,
    vary: Iterable[Any] = (),
    ttl: int | None = None,
) -> tuple[Any, str, bool]:
    """Return (value, etag, hit). On a miss, build the value and store it with a fresh ETag."""
    key = make_key(name, tags, request, vary)
    entry = cache.get(key)
    if entry is not None:
        return entry["data"], entry["etag"], True
    data = build()
    etag = '"' + hashlib.blake2b(f"{key}:{time.time_ns()}".encode(), digest_size=10).hexdigest() + '"'
    cache.set(key, {"data": data, "etag": etag}, default_ttl() if ttl is None else ttl)
    return data, etag, False


def cached_response(
    name: str,
    request,
    build: Callable[[], Any],
    *,
    tags: Iterable[str],
    vary: Iterable[Any] = (),
    ttl: int | None = None,
) -> Response:
    """A cached JSON response with X-Cache, ETag and conditional-GET (304) support."""
    data, etag, hit = cached(name, build, tags=tags, request=request, vary=vary, ttl=ttl)
    headers = {"X-Cache": "HIT" if hit else "MISS", "ETag": etag, "Cache-Control": "no-cache"}
    if etag in {tag.strip() for tag in request.headers.get("If-None-Match", "").split(",")}:
        return Response(status=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(data, headers=headers)


# ---------- Automatic invalidation ----------

_TRACKED: dict[type[Model], tuple[str, ...]] = {}
_IGNORED_FIELDS: dict[type[Model], frozenset[str]] = {}


def invalidate_model(model: type[Model]) -> None:
    """Invalidate the tags `model` is tracked under (for bulk writes, which send no signals)."""
    tags = _TRACKED.get(model)
    if tags:
        invalidate(*tags)


def _on_change(sender, update_fields=None, **kwargs) -> None:
    ignored = _IGNORED_FIELDS.get(sender)
    if update_fields and ignored and set(update_fields) <= ignored:
        return  # only bookkeeping fields changed: nothing cached depends on them
    invalidate_model(sender)


def track(model: type[Model], *tags: str, ignore_fields: Iterable[str] = ()) -> None:
    """
    Invalidate `tags` whenever an instance of `model` is saved or deleted.

    `ignore_fields`: saves limited to these fields (save(update_fields=[...])) don't invalidate,
    for bookkeeping columns that no cached response shows.
    """
    _TRACKED[model] = tuple(sorted(set(_TRACKED.get(model, ())) | set(tags)))
    if ignore_fields:
        _IGNORED_FIELDS[model] = frozenset(ignore_fields)
    uid = f"caching:{model._meta.label}"
    post_save.connect(_on_change, sender=model, dispatch_uid=f"{uid}:save")
    post_delete.connect(_on_change, sender=model, dispatch_uid=f"{uid}:delete")
