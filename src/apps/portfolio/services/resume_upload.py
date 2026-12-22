"""
Checks for a CV uploaded as a PDF from the dashboard.

The file is served publicly from the site's domain, so it must really be a PDF: the extension
and the browser's content type are not trusted, the file's own bytes are checked. The size limit
stays under what the dashboard's proxy can carry (Vercel functions accept about 4.5 MB).
"""

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile

from apps.portfolio.exceptions import InvalidCVUpload

HEAD_BYTES = 1024  # PDF readers accept the %PDF- header anywhere in the first 1 KB
TAIL_BYTES = 2048  # ...and the %%EOF marker near the end of the file


def max_upload_bytes() -> int:
    return int(getattr(settings, "CV_UPLOAD_MAX_BYTES", 4 * 1024 * 1024))


def human_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB".replace(".0 MB", " MB")
    return f"{max(1, round(size / 1024))} KB"


def validate_pdf(upload: UploadedFile | None) -> UploadedFile:
    """Return the upload if it's a usable PDF, otherwise raise a ValidationError for the owner."""
    if upload is None or not hasattr(upload, "read"):
        raise InvalidCVUpload("Choose a PDF file to upload.")
    name = (upload.name or "").strip()
    if not name.lower().endswith(".pdf"):
        raise InvalidCVUpload("Only PDF files can be used as your CV.")
    size = upload.size or 0
    if size == 0:
        raise InvalidCVUpload("That file is empty.")
    limit = max_upload_bytes()
    if size > limit:
        raise InvalidCVUpload(f"That PDF is {human_size(size)}. The limit is {human_size(limit)}; export it smaller.")

    upload.seek(0)
    head = upload.read(HEAD_BYTES)
    upload.seek(max(0, size - TAIL_BYTES))
    tail = upload.read(TAIL_BYTES)
    upload.seek(0)
    if b"%PDF-" not in head:
        raise InvalidCVUpload("That file isn't a valid PDF. Export your CV as PDF and try again.")
    if b"%%EOF" not in tail:
        raise InvalidCVUpload("That PDF looks incomplete. Export it again and try once more.")
    return upload
