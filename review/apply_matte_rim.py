#!/usr/bin/env python3
"""Apply render.MATTE_REPAIRS to ALREADY-DEPLOYED mattes, in place. Never re-mattes.

Why this exists: a rebuild reloads mattes from the artifacts store, a batch that predates the
narrow-ramp commit, and moves matte boundaries 10-15 px. To fix one rim, patch the deployed
mask file instead. The patch is the same function the pipeline uses (render.cover_matte_rim).

    python3 -I review/apply_matte_rim.py --photo-dir <.../photos/20250427-125441>            # dry run
    python3 -I review/apply_matte_rim.py --photo-dir <.../photos/20250427-125441> --write    # apply

Dry run by default. With --write it first copies the old mask to <photos>/../../matte-backups/<id>/
(OUTSIDE the photos tree on purpose: deploy.py publishes whole <id>/ folders, and
rebuild_manifest treats every folder under photos/ as a photo). It refuses to write unless
exactly one mask changes.
Needs opencv-contrib-python-headless and numpy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import cv2  # noqa: E402
import render  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photo-dir", type=Path, required=True)
    ap.add_argument("--write", action="store_true", help="apply (default: dry run)")
    ap.add_argument("--backup-dir", type=Path, default=None,
                    help="where the old mask is saved (default: <photo-dir>/../../matte-backups/<id>)")
    ap.add_argument("--expect", default=None,
                    help="comma-separated mask numbers that must be the ONLY ones to change "
                         "(default: derived from MATTE_REPAIRS owner, i.e. check the output)")
    args = ap.parse_args()
    d = args.photo_dir
    pid = d.name
    boxes = render.MATTE_REPAIRS.get(pid)
    if not boxes:
        raise SystemExit(f"no MATTE_REPAIRS entry for {pid!r}")
    meta = json.loads((d / "meta.json").read_text())
    scene = cv2.imread(str(d / "scene.jpg"))
    if scene is None:
        raise SystemExit(f"cannot read {d / 'scene.jpg'}")
    paths = [d / f"mask{i + 1}.png" for i in range(int(meta["masks"]))]
    edges = [cv2.imread(str(p), cv2.IMREAD_UNCHANGED) for p in paths]
    if any(e is None for e in edges):
        raise SystemExit("a mask file is missing or unreadable")
    out = render.cover_matte_rim(edges, scene, boxes)
    changed = [i + 1 for i, (a, b) in enumerate(zip(edges, out)) if (a != b).any()]
    px = {i: int((edges[i - 1] != out[i - 1]).sum()) for i in changed}
    print(f"photo      : {pid}   masks: {len(paths)}   mask size: {edges[0].shape[1]}x{edges[0].shape[0]}")
    print(f"would change: masks {changed}   pixels: {px}")
    for i in changed:
        print(f"  mask{i}.png sha256 now: {sha(paths[i - 1])}")
    if not changed:
        print("nothing to do (already patched?)")
        return 0
    expected = [int(x) for x in args.expect.split(",")] if args.expect else None
    if expected is not None and changed != expected:
        raise SystemExit(f"STOP: expected masks {expected} to change, got {changed}")
    if len(changed) != 1:
        raise SystemExit("STOP: exactly one mask should change; got %s" % changed)
    if not args.write:
        print("dry run: nothing written (use --write)")
        return 0
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_dir = args.backup_dir or d.resolve().parent.parent / "matte-backups" / pid
    if backup_dir.resolve() == d.resolve() or d.resolve() in backup_dir.resolve().parents:
        raise SystemExit("STOP: the backup directory must be outside the photo folder")
    backup_dir.mkdir(parents=True, exist_ok=True)
    for i in changed:
        backup = backup_dir / f"{paths[i - 1].name}.{stamp}"
        shutil.copy2(paths[i - 1], backup)
        cv2.imwrite(str(paths[i - 1]), out[i - 1], [cv2.IMWRITE_PNG_COMPRESSION, 9])
        print(f"wrote mask{i}.png   backup: {backup}   sha256 new: {sha(paths[i - 1])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
