"""Capture time from a photo's EXIF, shared by add_photo and retime.

The photo id is the capture timestamp. The Xreal Beam Pro writes it into the
plain DateTime tag (verified against the filename ids of the whole collection),
and ordinary cameras use DateTimeOriginal/Digitized; the file mtime is only the
last resort because a copy or upload resets it.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

EXIF_DATETIME_ORIGINAL = 36867
EXIF_DATETIME_DIGITIZED = 36868
EXIF_DATETIME = 306
EXIF_IFD = 0x8769
EXIF_FORMAT = "%Y:%m:%d %H:%M:%S"


def _from_tag(value: object) -> datetime | None:
    try:
        return datetime.strptime(str(value).strip(), EXIF_FORMAT)
    except (TypeError, ValueError):
        return None


def capture_time(path: Path) -> datetime:
    """When the photo was taken; falls back to the file mtime."""
    try:
        from PIL import Image

        with Image.open(path) as image:
            exif = image.getexif()
            nested = exif.get_ifd(EXIF_IFD) if exif else {}
            for tag in (EXIF_DATETIME_ORIGINAL, EXIF_DATETIME_DIGITIZED):
                taken = _from_tag(nested.get(tag))
                if taken:
                    return taken
            taken = _from_tag(exif.get(EXIF_DATETIME))
            if taken:
                return taken
    except (OSError, ValueError):
        pass
    return datetime.fromtimestamp(path.stat().st_mtime)
