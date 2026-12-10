#!/usr/bin/env python3
"""Add uploaded photos to an album, render them and score them.

    add_photo.py --album SLUG --visibility public|private FILES...

Runs with the sbs3d venv (cv2/torch-free render stack). Each file is copied to
the source folder as SV_<date>_<time>.jpg, rendered into the album's tree, pinned
to the album in album_overrides.txt, the manifest is rebuilt and the new photos
are scored. Public trees are redeployed.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import albums as album_rules  # noqa: E402
import library  # noqa: E402
from capture import capture_time  # noqa: E402
from render import NotStereo, render_fallback, render_photo  # noqa: E402

REPO = Path(os.environ.get("RP_REPO", Path(__file__).resolve().parent.parent))
import paths as _paths
SOURCE = _paths.SOURCE

# The learned depth maps (desktop DAV2 batch). A new photo that has none is still
# rendered — SGBM — but it is flagged in the admin's depth worklist, because SGBM
# cannot see a textureless floor and the result reads as "the top slides, the
# bottom is nailed down" (20261208-114227).
DAV2_DIR = Path(os.environ.get("RP_DAV2_DIR", Path.home() / "artifacts" / "dav2-valencia"))
DEPTH_ISSUES = _paths.STATE / "depth-issues.json"


def dav2_map(pid: str) -> Path | None:
    """The learned depth map for this photo id, if the desktop batch produced one."""
    candidate = DAV2_DIR / f"dav2_{pid.replace('-', '_')}.png"
    return candidate if candidate.is_file() else None


def mark_depth_fallback(pid: str) -> None:
    """Record in the admin's depth worklist that this photo has no learned depth."""
    try:
        data = json.loads(DEPTH_ISSUES.read_text())
        if not isinstance(data, dict):
            data = {"issues": {}}
    except (OSError, ValueError):
        data = {"issues": {}}
    issues = data.setdefault("issues", {})
    issues[str(pid)] = {"note": "ohne DAV2-Depth gerendert (SGBM) — Tiefe neu erzeugen"}
    DEPTH_ISSUES.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEPTH_ISSUES.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    tmp.replace(DEPTH_ISSUES)


def next_id(base: datetime, taken: set[str]) -> str:
    stamp = base.timestamp()
    while True:
        pid = datetime.fromtimestamp(stamp).strftime("%Y%m%d-%H%M%S")
        if pid not in taken:
            taken.add(pid)
            return pid
        stamp += 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--album", required=True)
    ap.add_argument("--visibility", choices=("public", "private"), required=True)
    ap.add_argument("files", nargs="+")
    args = ap.parse_args()

    tree = library.PUBLIC if args.visibility == "public" else library.PRIVATE
    taken = {p.name for p in (tree / "photos").glob("*") if p.is_dir()}
    for other in (library.PUBLIC, library.PRIVATE):
        taken |= {p.name for p in (other / "photos").glob("*") if p.is_dir()}
    taken |= {p.stem[3:].replace("_", "-") for p in SOURCE.glob("SV_*.jpg")}

    SOURCE.mkdir(parents=True, exist_ok=True)
    (tree / "photos").mkdir(parents=True, exist_ok=True)
    created = []
    skipped = []
    for path_str in args.files:
        src = Path(path_str)
        if not src.is_file():
            print(f"skip missing {src}", file=sys.stderr)
            continue
        base = capture_time(src)
        mtime_id = base.strftime("%Y%m%d-%H%M%S")
        pid = mtime_id if mtime_id not in taken else next_id(base, taken)
        taken.add(pid)

        original = SOURCE / f"SV_{pid[:8]}_{pid[9:]}.jpg"
        original_existed = original.exists()
        shutil.copy2(src, original)
        out = tree / "photos" / pid
        depth_map = dav2_map(pid)
        try:
            meta = render_photo(original, out, depth_source=depth_map)
            state = "2.5D" if depth_map else "2.5D, SGBM (kein DAV2-Depth)"
        except NotStereo as exc:  # only SBS pairs belong in the collection
            shutil.rmtree(out, ignore_errors=True)
            if not original_existed:
                original.unlink(missing_ok=True)
            skipped.append(src.name)
            print(f"skip {src.name}: kein SBS-Paar ({exc})", file=sys.stderr)
            continue
        except Exception as exc:  # stereo pair whose depth failed: keep as plain entry
            meta = render_fallback(original, out)
            state = f"plain ({exc})"
        created.append(pid)
        if depth_map is None:
            mark_depth_fallback(pid)
        print(f"{pid} -> {args.album} [{args.visibility}] {state}")

        with album_rules.OVERRIDES_FILE.open("a") as handle:
            handle.write(f"{pid} {args.album}\n")

    if skipped:
        print(f"{len(created)} hinzugefügt, {len(skipped)} übersprungen (kein SBS-Paar)")

    payload = {"ids": created, "skipped": skipped,
               "album": args.album, "visibility": args.visibility,
               "score_ok": None, "deploy_ok": None, "deploy_message": ""}
    if not created:
        print(json.dumps(payload))
        print("nothing added", file=sys.stderr)
        return 1

    library.rebuild_manifest(tree)
    # Rescore the whole collection: sharpness/depth are percentile ranks, so a
    # single-photo pass would always read 0.
    score_run = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "score.py")],
        check=False)
    score_ok = score_run.returncode == 0
    deploy_ok, deploy_message = True, ""
    if args.visibility == "public":
        # A new/changed public album needs its cover before the deploy gate runs
        # (deploy.py verifies every published album's cover).
        covers_run = subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parent / "covers.py"),
             "--build", str(tree)], check=False)
        if covers_run.returncode != 0:
            deploy_ok, deploy_message = False, "Cover-Neuerzeugung fehlgeschlagen"
        else:
            deploy_ok, deploy_message = library.deploy()
        print(f"deploy {'OK' if deploy_ok else 'FAIL'}: {deploy_message}")
    payload.update({"score_ok": score_ok, "deploy_ok": deploy_ok,
                    "deploy_message": deploy_message})
    print(json.dumps(payload))
    return 0 if score_ok and deploy_ok else 1


if __name__ == "__main__":
    sys.exit(main())
