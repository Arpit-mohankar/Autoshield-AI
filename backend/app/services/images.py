"""Storage for uploaded damage photos.

Images live in the uploads volume and are referenced by an opaque id. Only that id goes
into graph state, so checkpoints stay small and photos are never stored in Postgres.
"""

import base64
import re
import uuid
from pathlib import Path

ALLOWED_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
_MAGIC = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
}
_REF_RE = re.compile(r"^[0-9a-f]{32}\.(jpg|png|webp)$")


class ImageError(ValueError):
    pass


def sniff_mime(data: bytes) -> str | None:
    """Detect the real type from the file header; never trust the client's content-type."""
    for magic, mime in _MAGIC.items():
        if data.startswith(magic):
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def save_image(data: bytes, upload_dir: str, max_bytes: int) -> str:
    if not data:
        raise ImageError("Empty file")
    if len(data) > max_bytes:
        raise ImageError(f"Image is larger than {max_bytes // (1024 * 1024)} MB")
    mime = sniff_mime(data)
    if mime not in ALLOWED_TYPES:
        raise ImageError("Only JPEG, PNG or WebP images are accepted")
    ref = f"{uuid.uuid4().hex}.{ALLOWED_TYPES[mime]}"
    path = Path(upload_dir)
    path.mkdir(parents=True, exist_ok=True)
    (path / ref).write_bytes(data)
    return ref


def load_image_data_url(ref: str, upload_dir: str) -> str:
    if not _REF_RE.match(ref):  # blocks path traversal like ../../etc/passwd
        raise ImageError("Invalid image reference")
    path = Path(upload_dir) / ref
    if not path.is_file():
        raise ImageError("Image not found")
    data = path.read_bytes()
    return f"data:{sniff_mime(data)};base64,{base64.b64encode(data).decode()}"
