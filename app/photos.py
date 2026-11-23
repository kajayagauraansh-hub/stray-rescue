"""Checking and cleaning uploaded photos."""

import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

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


def save_photo(jpeg: bytes, upload_dir: Path) -> str:
    """Save under a random name and return that name (not the full path)."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.jpg"
    (upload_dir / name).write_bytes(jpeg)
    return name
