"""
Uploaded images: converted to WebP, named after what they show, and always described.

- `optimise()` re-encodes an upload as WebP (EXIF rotation applied, metadata dropped, long side
  capped), which is usually far smaller than the original JPEG/PNG.
- Files get clean names: "profile/merci-ruyanga-1a2b3c4d.webp". The suffix is a hash of the
  content, so a new picture always gets a new URL and media can be cached "forever" by browsers
  and CDNs (see config/urls.py), while re-processing the same picture gives the same name.
- `ImageModelMixin` does this on save for the fields a model lists in `IMAGES`, and fills in
  descriptive alt text when none was given, so every stored image has alt text (also enforced by a
  database constraint on each model).
"""

from __future__ import annotations

import functools
import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath

from django.core.files.base import ContentFile
from django.db import models
from PIL import Image, ImageOps

MAX_SIDE = 2400  # px; plenty for a 2x retina hero, far below what phones upload
WEBP_QUALITY = 82
WEBP_METHOD = 4  # 6 compresses ~5% better but takes ~2x as long
HASH_LENGTH = 8
_HASHED_NAME = re.compile(r"-[0-9a-f]{%d}\.webp$" % HASH_LENGTH)


def slugify(text: str) -> str:
    """
    Lowercase words joined by hyphens; "&" reads as "and". Same rule as the site's labSlug(), so
    slugs made here match the links the frontend already builds from titles.
    """
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii").lower()
    text = text.replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


@functools.lru_cache(maxsize=32)
def optimise(data: bytes, max_side: int = MAX_SIDE) -> bytes:
    """
    Return the image re-encoded as WebP. Raises PIL errors for files that aren't images.
    Memoized: seeding converts the same pictures on every run.
    """
    with Image.open(io.BytesIO(data)) as source:
        rotated = ImageOps.exif_transpose(source)  # a new image, upright per its EXIF tag
        image: Image.Image = rotated if rotated is not None else source.copy()
        image.load()
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB")
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "WEBP", quality=WEBP_QUALITY, method=WEBP_METHOD)
    return out.getvalue()


def content_name(folder: str, slug: str, data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()[:HASH_LENGTH]
    return str(PurePosixPath(folder) / f"{slug or 'image'}-{digest}.webp")


def is_optimised(name: str) -> bool:
    return bool(_HASHED_NAME.search(name or ""))


def keep_name(instance, filename: str) -> str:
    """
    upload_to for optimised images: ImageModelMixin already chose the full name. A file saved
    some other way (FieldFile.save) has no folder yet and goes to uploads/.
    """
    return filename if "/" in filename else f"uploads/{filename}"


class SafeImageField(models.ImageField):
    """
    An ImageField whose stored width/height never crash a page. Django fills empty dimension
    fields by opening the file when a record loads; if the file has gone missing (an empty media
    volume, a failed copy), that raised and took every page showing the record down with it.
    Here a missing or unreadable file just leaves the dimensions empty.
    """

    def update_dimension_fields(self, instance, force=False, *args, **kwargs):
        try:
            super().update_dimension_fields(instance, force, *args, **kwargs)
        except (OSError, ValueError, SyntaxError):
            for name in (getattr(self, "width_field", None), getattr(self, "height_field", None)):
                if name:
                    setattr(instance, name, None)


@dataclass(frozen=True)
class ImageSpec:
    """How one image field is stored: its folder, what its slug is made from, and its alt text field."""

    folder: str
    slug_from: str  # attribute (or property) of the model
    alt_field: str
    suffix: str = ""  # e.g. "architecture", to tell two images of one record apart


class ImageModelMixin:
    """Optimise new uploads and guarantee alt text for the image fields listed in IMAGES."""

    IMAGES: dict[str, ImageSpec] = {}

    def default_alt(self, field: str) -> str:  # pragma: no cover - every model overrides it
        return ""

    def prepare_images(self) -> None:
        for field, spec in self.IMAGES.items():
            file = getattr(self, field)
            if not file:
                setattr(self, spec.alt_field, getattr(self, spec.alt_field, "") or "")
                continue
            if not getattr(self, spec.alt_field, "").strip():
                setattr(self, spec.alt_field, self.default_alt(field))
            if getattr(file, "_committed", True):
                continue  # already stored; untouched by this save
            file.seek(0)
            data = optimise(file.read())
            slug = "-".join(filter(None, [slugify(str(getattr(self, spec.slug_from, "") or "")), spec.suffix]))
            setattr(self, field, ContentFile(data, name=content_name(spec.folder, slug, data)))

    def save(self, *args, **kwargs):
        self.prepare_images()
        super().save(*args, **kwargs)  # type: ignore[misc]
