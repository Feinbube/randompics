"""Grow each matte into the object's own rim that the depth model dropped.

A thin, high-contrast structure (a tusk, an ear rim, a horn) sits in front of
background, and the depth model reads it as background. It then belongs to no
matte: the base mesh draws it and folds there, dragging sky into the stone.

This pass grows a matte only through pixels that
  (a) lie within RIM_REACH px of the matte,
  (b) are not already claimed by another matte,
  (c) pass a colour test against the matte's own rim colour, and
  (d) stay inside a flood connected to the matte.
The colour test is what keeps foliage and sky out: a rim that reads as the
object continues; a background of another colour does not.

Runs on CPU, on existing assets, seconds per photo. `--dry-run` (default) only
reports; `--write` backs the masks up outside the photos tree and rewrites them.

Usage: repair_mattes.py <photo-dir> [--write] [--reach 40] [--tol 34] [--cap 4.0]
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np


def fill_enclosed_holes(mask: np.ndarray, min_px: int = 8) -> tuple[np.ndarray, int]:
    """Make pixels that are ENCLOSED by the matte opaque.

    A learned alpha can go transparent inside a subject (a dark fold); the plate
    behind it is an inpainted guess, so every such pixel paints invented colour -
    a sky-blue patch in a shaded ear. Enclosed means it cannot be seen through:
    a real gap (between two legs) connects to the border and is left alone.
    """
    binary = mask >= 128
    h, w = binary.shape
    pad = np.zeros((h + 2, w + 2), np.uint8)
    pad[1:-1, 1:-1] = binary.astype(np.uint8)
    flood = pad.copy()
    cv2.floodFill(flood, np.zeros((h + 4, w + 4), np.uint8), (0, 0), 2)
    enclosed = (flood[1:-1, 1:-1] == 0) & ~binary
    if not enclosed.any():
        return mask, 0
    n, labels, stats, _ = cv2.connectedComponentsWithStats(enclosed.astype(np.uint8), connectivity=8)
    keep = np.zeros_like(enclosed)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= min_px:
            keep |= labels == i
    if not keep.any():
        return mask, 0
    soft = cv2.GaussianBlur((keep | binary).astype(np.float32), (0, 0), 1.0)
    out = np.maximum(mask.astype(np.float32), np.clip(soft, 0, 1) * 255.0).astype(np.uint8)
    return out, int(keep.sum())


def rim_colour(scene: np.ndarray, binary: np.ndarray) -> np.ndarray:
    """Median colour of the matte's own outer band (3 px inside its boundary)."""
    core = cv2.erode(binary.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    band = binary & ~core
    if not band.any():
        band = binary
    px = scene[band].reshape(-1, 3).astype(np.float32)
    return np.median(px, axis=0)


def grow_one(mask: np.ndarray, scene: np.ndarray, claimed: np.ndarray,
             reach: int, tol: float, cap_frac: float) -> tuple[np.ndarray, int]:
    binary = mask >= 128
    if not binary.any():
        return mask, 0
    h, w = binary.shape
    colour = rim_colour(scene, binary)
    # pixels within `reach` of the matte
    dist = cv2.distanceTransform((~binary).astype(np.uint8), cv2.DIST_L2, 5)
    near = (dist <= reach) & ~claimed
    diff = np.abs(scene.astype(np.float32) - colour[None, None, :]).max(axis=2)
    cand = near & (diff <= tol) & ~claimed
    if not cand.any():
        return mask, 0
    grown = binary.copy()
    three = np.ones((3, 3), np.uint8)
    for _ in range(reach):
        nxt = ((cv2.dilate(grown.astype(np.uint8), three) > 0) & cand) | grown
        if (nxt == grown).all():
            break
        grown = nxt
    patch = grown & ~binary
    if not patch.any():
        return mask, 0
    if patch.sum() > cap_frac / 100.0 * max(binary.sum(), 1):
        return mask, -int(patch.sum())          # refused: runaway growth
    soft = cv2.GaussianBlur((patch | binary).astype(np.float32), (0, 0), 1.0)
    soft = np.clip(soft, 0, 1) * 255.0
    out = np.maximum(mask.astype(np.float32), soft).astype(np.uint8)
    return out, int(patch.sum())


def main() -> int:
    photo = Path(sys.argv[1])
    write = "--write" in sys.argv
    holes_only = "--holes-only" in sys.argv
    reach = int(sys.argv[sys.argv.index("--reach") + 1]) if "--reach" in sys.argv else 40
    tol = float(sys.argv[sys.argv.index("--tol") + 1]) if "--tol" in sys.argv else 34
    cap = float(sys.argv[sys.argv.index("--cap") + 1]) if "--cap" in sys.argv else 4.0

    scene = cv2.imread(str(photo / "scene.jpg"), cv2.IMREAD_COLOR)
    if scene is None:
        raise SystemExit(f"no scene.jpg in {photo}")
    masks = sorted(photo.glob("mask*.png"), key=lambda p: int(p.stem[4:]))
    if not masks:
        raise SystemExit(f"no masks in {photo}")
    loaded = []
    for m in masks:
        img = cv2.imread(str(m), cv2.IMREAD_UNCHANGED)
        if img is None:
            continue
        if img.ndim == 3:
            img = img[..., -1]
        if img.shape != scene.shape[:2]:
            img = cv2.resize(img, (scene.shape[1], scene.shape[0]), interpolation=cv2.INTER_LINEAR)
        loaded.append((m, img))

    claimed = np.zeros(scene.shape[:2], bool)
    for _, img in loaded:
        claimed |= img >= 128

    total = 0
    report = []
    report_holes: list[tuple[str, int]] = []
    out_masks = []
    for m, img in loaded:
        img, filled = fill_enclosed_holes(img)
        if filled:
            report_holes.append((m.name, filled))
        # the matte itself is exempt from the "already claimed" test
        own = img >= 128
        others = claimed & ~own
        new, added = (img, 0) if holes_only else grow_one(img, scene, others, reach, tol, cap)
        out_masks.append((m, new))
        total += max(added, 0)
        report.append((m.name, added))

    print(f"{photo.name}: reach {reach} tol {tol} cap {cap}%")
    for name, n in report_holes:
        print(f"  {name:<10} filled {n} enclosed px")
    for name, added in report:
        flag = "refused" if added < 0 else "added"
        print(f"  {name:<10} {flag} {abs(added)} px")
    print(f"total added: {total} px")

    if not write:
        print("dry run (use --write)")
        return 0
    backup = photo.parent.parent / "matte-backups" / photo.name
    backup.mkdir(parents=True, exist_ok=True)
    for m, img in out_masks:
        shutil.copy2(m, backup / f"{m.name}.orig")
        cv2.imwrite(str(m), img, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    print(f"wrote {len(out_masks)} masks (backup {backup})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
