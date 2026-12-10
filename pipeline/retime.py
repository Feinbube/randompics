#!/usr/bin/env python3
"""Re-stamp photo ids from EXIF capture time, so albums list photos in shot order.

A photo id is its capture timestamp. `add_photo.py` falls back to the file mtime
when a file carries no EXIF, and a copy or transfer resets that mtime, so an
upload can end up numbered in upload order instead of capture order. This tool
renames those photos in place and rewrites every store that keys on the id:
source filenames, both build trees, album pins, scores, analysis, duplicate
groups, depth/reflection marks, cover pins, manifests and covers.

    retime.py --album unitedxr            # dry run: print the renames
    retime.py --album unitedxr --apply    # perform them
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import library  # noqa: E402
from albums import OVERRIDES_FILE, album_for, photo_id, read_overrides  # noqa: E402
from capture import capture_time  # noqa: E402

REPO = Path(os.environ.get("RP_REPO", Path(__file__).resolve().parent.parent))
import paths as _paths
SOURCE = _paths.SOURCE
STATE = Path(os.environ.get("RP_SHARES_ROOT", "/srv/randompics"))
BACKUP_ROOT = Path(os.environ.get("RP_RETIME_BACKUP", Path.home() / "artifacts"))

SCORES = STATE / "scores.json"
ANALYSIS = STATE / "analysis.json"
DUPLICATES = STATE / "duplicates.json"
REFLECTIONS = STATE / "reflections.json"
DEPTH_ISSUES = STATE / "depth-issues.json"
COVER_PINS = STATE / "covers.json"


def planned_renames(album: str | None) -> dict[str, str]:
    """old id -> new id for every photo whose EXIF time differs from its id."""
    overrides = read_overrides()
    by_id = {}
    for path in sorted(SOURCE.glob("SV_*.jpg")):
        by_id[photo_id(path)] = path
    renames = {}
    for pid, path in by_id.items():
        if album and (overrides.get(pid) or album_for(pid)) != album:
            continue
        new = capture_time(path).strftime("%Y%m%d-%H%M%S")
        if new != pid:
            renames[pid] = new
    return renames


def validate(renames: dict[str, str]) -> list[str]:
    """Abort on collisions instead of letting two photos claim one id."""
    problems = []
    all_ids = {photo_id(path) for path in SOURCE.glob("SV_*.jpg")}
    targets = set(renames.values())
    for old, new in renames.items():
        if not re.fullmatch(r"\d{8}-\d{6}", new):
            problems.append(f"{old}: bogus target {new}")
        if new != old and new in all_ids:
            problems.append(f"{old} -> {new}: id already exists")
        for tree in (library.PUBLIC, library.PRIVATE):
            if (tree / "photos" / new).is_dir() and old != new:
                problems.append(f"{old} -> {new}: render dir exists in {tree.name}")
    if len(targets) != len(renames):
        problems.append("two photos resolve to the same capture second")
    return problems


def _save_json(path: Path, payload: dict, mode_from: Path | None = None) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    if mode_from is not None and mode_from.exists():
        os.chmod(tmp, mode_from.stat().st_mode & 0o777)
    tmp.replace(path)


def update_scores(mapping: dict[str, str]) -> None:
    data = json.loads(SCORES.read_text())
    scores = data.get("scores") or {}
    renamed = {}
    for pid, row in scores.items():
        new = mapping.get(pid, pid)
        if isinstance(row, dict):
            row = dict(row)
            if row.get("nearest") in mapping:
                row["nearest"] = mapping[row["nearest"]]
        renamed[new] = row
    data["scores"] = renamed
    _save_json(SCORES, data, SCORES)


def update_analysis(mapping: dict[str, str]) -> None:
    data = json.loads(ANALYSIS.read_text())
    photos = data.get("photos") or {}
    data["photos"] = {mapping.get(pid, pid): row for pid, row in photos.items()}
    _save_json(ANALYSIS, data, ANALYSIS)


def update_duplicates(mapping: dict[str, str]) -> None:
    data = json.loads(DUPLICATES.read_text())
    groups = []
    for group in data.get("groups") or []:
        renamed = []
        for pid in group:
            new = mapping.get(pid, pid)
            if new not in renamed:
                renamed.append(new)
        groups.append(renamed)
    data["groups"] = groups
    _save_json(DUPLICATES, data, DUPLICATES)


def update_reflections(mapping: dict[str, str]) -> None:
    data = json.loads(REFLECTIONS.read_text())
    photos = data.get("photos") or []
    data["photos"] = sorted({str(mapping.get(pid, pid)) for pid in photos})
    _save_json(REFLECTIONS, data, REFLECTIONS)


def update_depth_issues(mapping: dict[str, str]) -> None:
    data = json.loads(DEPTH_ISSUES.read_text())
    issues = data.get("issues") or {}
    data["issues"] = {mapping.get(pid, pid): row for pid, row in issues.items()}
    _save_json(DEPTH_ISSUES, data, DEPTH_ISSUES)


def update_cover_pins(mapping: dict[str, str]) -> None:
    pins = json.loads(COVER_PINS.read_text())
    changed = {album: mapping.get(pid, pid) for album, pid in pins.items()}
    _save_json(COVER_PINS, changed, COVER_PINS)


def update_overrides(mapping: dict[str, str]) -> None:
    lines = []
    for line in OVERRIDES_FILE.read_text().splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] in mapping and not line.lstrip().startswith("#"):
            line = f"{mapping[parts[0]]} {parts[1]}"
        lines.append(line)
    OVERRIDES_FILE.write_text("\n".join(lines) + "\n")


def move_render_dirs(mapping: dict[str, str]) -> list[str]:
    moved = []
    for tree in (library.PUBLIC, library.PRIVATE):
        for old, new in mapping.items():
            src = tree / "photos" / old
            if src.is_dir():
                src.rename(tree / "photos" / new)
                moved.append(f"{tree.name}: {old} -> {new}")
    return moved


def backup_state() -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = BACKUP_ROOT / f"randompics-retime-{stamp}"
    target.mkdir(parents=True, exist_ok=False)
    for path in (SCORES, ANALYSIS, DUPLICATES, REFLECTIONS, DEPTH_ISSUES,
                 COVER_PINS, OVERRIDES_FILE):
        if path.exists():
            shutil.copy2(path, target / path.name)
    return target


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--album", help="only photos pinned to this album slug")
    ap.add_argument("--apply", action="store_true", help="perform the renames (default: dry run)")
    args = ap.parse_args()

    renames = planned_renames(args.album)
    if not renames:
        print("nothing to retime")
        return 0
    problems = validate(renames)
    if problems:
        for problem in problems:
            print("error:", problem, file=sys.stderr)
        return 2
    print(f"{len(renames)} photo(s) to retime:")
    for old, new in sorted(renames.items(), key=lambda kv: kv[1]):
        print(f"  {old} -> {new}")
    if not args.apply:
        print("dry run; pass --apply to perform")
        return 0

    backup = backup_state()
    print(f"state backup: {backup}")
    for old, new in renames.items():
        source = SOURCE / f"SV_{old[:8]}_{old[9:]}.jpg"
        source.rename(SOURCE / f"SV_{new[:8]}_{new[9:]}.jpg")
    for line in move_render_dirs(renames):
        print("moved", line)
    update_overrides(renames)
    update_scores(renames)
    if ANALYSIS.exists():
        update_analysis(renames)
    if DUPLICATES.exists():
        update_duplicates(renames)
    if REFLECTIONS.exists():
        update_reflections(renames)
    if DEPTH_ISSUES.exists():
        update_depth_issues(renames)
    if COVER_PINS.exists():
        update_cover_pins(renames)

    for tree in (library.PUBLIC, library.PRIVATE):
        if tree.is_dir():
            library.rebuild_manifest(tree)
            subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "covers.py"),
                            "--build", str(tree)], check=True)
    print(f"retimed {len(renames)} photo(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
