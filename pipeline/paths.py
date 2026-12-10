"""Where the code ends and the data begins.

The git clone holds only code. Rendered galleries, the originals and production
state live under ``RP_ROOT`` (default ``/srv/randompics``) so the clone can be
reset, re-cloned or cleaned without touching either.

    RP_ROOT/build            public build tree (photos, covers, manifest.json)
    RP_ROOT/build-private    the private tree
    RP_ROOT/source/Valencia   the SBS originals
    RP_ROOT/*.txt            album_overrides, exclude, non_sbs, private_albums
    RP_ROOT/admin.json       admin credentials (written by admin/app.py)

Until the migration has run, every lookup falls back to the old in-repo path, so
importing this module is safe before and after the move. Set ``RP_ROOT`` to point
somewhere else; ``RP_SHARES_ROOT`` is still honoured because admin/app.py used it.

Why this exists: the four ``*.txt`` production lists used to be *tracked* files, so
the production clone could never be pulled or reset without clobbering real data.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.get("RP_ROOT") or os.environ.get("RP_SHARES_ROOT") or "/srv/randompics")


def _pick(name: str) -> Path:
    """``ROOT/name`` once it exists, else the legacy in-repo path, else ``ROOT/name``."""
    migrated = ROOT / name
    legacy = REPO / name
    if migrated.exists() or not legacy.exists():
        return migrated
    return legacy


BUILD = _pick("build")
BUILD_PRIVATE = _pick("build-private")
SOURCE = _pick("source") / "Valencia"

# Production state: the four lists the build reads and writes.
STATE = ROOT
EXCLUDE_FILE = STATE / "exclude.txt"
NON_SBS_FILE = STATE / "non_sbs.txt"
PRIVATE_FILE = STATE / "private_albums.txt"
OVERRIDES_FILE = STATE / "album_overrides.txt"


def state_file(name: str, legacy: Path | None = None) -> Path:
    """A production file in ``ROOT``; ``legacy`` is the pre-migration location."""
    migrated = STATE / name
    if migrated.exists() or legacy is None or not legacy.exists():
        return migrated
    return legacy


BUILDS = (BUILD, BUILD_PRIVATE)

# Album labels/subtitles, edited in the admin UI and published (filtered) as
# /albums.json. Production state: in the repo they made every rename a dirty tree.
ALBUMS = state_file("albums.json", REPO / "web" / "albums.json")
