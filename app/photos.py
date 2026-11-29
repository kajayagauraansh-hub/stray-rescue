"""Checking, cleaning, saving and loading report photos."""

import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from sqlalchemy import Connection, text

MAX_UPLOAD_BYTES = 10 * 1024 * 1024   # 10 MB; the browser normally shrinks photos first
MAX_SIDE_PX = 1600                    # longest side after resizing
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}

# Refuse absurdly large images ("decompression bombs") that could exhaust memory.
Image.MAX_IMAGE_PIXELS = 40_000_000


class PhotoError(ValueError):
    """The upload is missing, too big, or not a usable image."""


def clean_photo(data: bytes) -> bytes:
    """Return a resized JPEG with all metadata removed.

    Phone photos carry EXIF metadata, which can include the exact GPS position
    and the phone model. Re-saving the pixels into a fresh JPEG drops all of it.
    """
    if not data:
        raise PhotoError("Please add a photo of the animal.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise PhotoError("That photo is too large. Please use one under 10 MB.")

    try:
        img = Image.open(BytesIO(data))
        img.load()
    except Exception as exc:  # Pillow raises many different error types
        raise PhotoError("We couldn't read that file. Please upload a JPEG or PNG photo.") from exc

    if img.format not in ALLOWED_FORMATS:
        raise PhotoError("Please upload a JPEG, PNG or WebP photo.")

    img = ImageOps.exif_transpose(img)   # apply the phone's rotation before dropping EXIF
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))

    out = BytesIO()
    img.save(out, format="JPEG", quality=80, optimize=True)
    return out.getvalue()


def save_photo(conn: Connection, jpeg: bytes) -> str:
    """Save in the photos table under a random name, and return that name.

    It's saved in the same transaction as the report, so a failed report leaves no photo.
    """
    name = f"{uuid.uuid4().hex}.jpg"
    conn.execute(text("insert into photos (name, data) values (:name, :data)"), {"name": name, "data": jpeg})
    return name


def load_photo(conn: Connection, name: str | None, upload_dir: Path) -> bytes | None:
    """A saved photo's bytes, or None. Photos from before migration 007 are files on disk."""
    if not name:
        return None
    data = conn.execute(text("select data from photos where name = :name"), {"name": name}).scalar_one_or_none()
    if data is not None:
        return bytes(data)
    path = upload_dir / name
    return path.read_bytes() if path.is_file() else None
