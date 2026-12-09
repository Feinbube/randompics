"""Cache-busting stamp for a photo's render assets (stdlib only).

Shared by build.py (which writes the manifest) and library.rebuild_manifest (the admin
UI and import tools rewrite manifests without rendering). The latter used to drop the
stamp, so every admin move or visibility change sent the viewer back to unstamped URLs
that browsers keep for max-age.
"""

from __future__ import annotations

from pathlib import Path


def asset_stamp(folder: Path) -> str:
    """Cache-busting stamp for a photo's render assets.

    The mask and plate files keep their names across builds and the vhost sends
    max-age=3600, so a rebuilt matte is invisible to a browser that already has
    the old file. The viewer appends this stamp to those URLs; it changes
    whenever any of them is rewritten.
    """
    newest = 0
    # Every per-photo file the viewer requests with this stamp, not only the
    # layered-render ones: a rebuilt right eye or SBS pair must bust the cache too.
    for name in ("scene.jpg", "scene-r.jpg", "scene-bg.jpg", "depth.jpg", "depth-bg.jpg",
                 "sbs.jpg", "sbs-raw.jpg", "thumb.jpg", "thumb_sbs.jpg"):
        path = folder / name
        if path.exists():
            newest = max(newest, path.stat().st_mtime_ns)
    for path in folder.glob("mask*.png"):
        newest = max(newest, path.stat().st_mtime_ns)
    return format(newest, "x")[-10:]
