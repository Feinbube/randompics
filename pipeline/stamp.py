"""Cache-busting stamp for a photo's render assets (stdlib only).

Shared by build.py (which writes the manifest) and library.rebuild_manifest (the admin
UI and import tools rewrite manifests without rendering). The latter used to drop the
stamp, so every admin move or visibility change sent the viewer back to unstamped URLs
that browsers keep for max-age.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

# Every per-photo file the viewer requests with this stamp, not only the
# layered-render ones: a rebuilt right eye or SBS pair must bust the cache too.
ASSET_NAMES = ("scene.jpg", "scene-r.jpg", "scene-bg.jpg", "depth.jpg", "depth-bg.jpg",
               "sbs.jpg", "sbs-raw.jpg", "thumb.jpg", "thumb_sbs.jpg")


def asset_stamp(folder: Path) -> str:
    """Cache-busting stamp for a photo's render assets.

    The mask and plate files keep their names across builds and the vhost sends
    max-age=3600, so a rebuilt matte is invisible to a browser that already has
    the old file. The viewer appends this stamp to those URLs.

    The stamp is a hash of the FILES' CONTENT, not of their mtimes. A newest-mtime
    stamp cannot see a change that does not move the maximum: two files written in
    one burst share a timestamp, and rewriting one of them to the same or an older
    time leaves the stamp identical, so the browser keeps the stale asset. Same
    trap made the naive test (bump file A, then file B, expect a new stamp each
    time) fail on the second bump.
    """
    digest = hashlib.sha1()
    for name in ASSET_NAMES:
        path = folder / name
        if path.is_file():
            digest.update(name.encode())
            digest.update(path.read_bytes())
    for path in sorted(folder.glob("mask*.png"), key=lambda p: p.name):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:10]
