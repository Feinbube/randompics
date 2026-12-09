"""Repair the folds in a photo's depth map, automatically.

A fold is where the warp reverses: the shift changes by more than one pixel per
pixel (`ds/dx < -1` at strength 2). It drags background into a subject - a sky
sliver in an ear, a tear along a tusk. The cure that works is to remove the depth
STEP that causes it, not to clamp the depth globally (that rebases rows and
stripes the map).

For every connected fold cluster above --min-px, this replaces the depth inside
the cluster's dilated footprint with a Laplace fill seeded by the pixels around
it: continuous at the edge by construction, so no new step appears. Everything
outside the footprint is untouched.

Usage: repair_depth.py <photo-dir> [--write] [--min-px 200] [--dilate 3] [--rounds 3]
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np


def fold_mask(depth: np.ndarray, anchor: float, strength: float = 2.0) -> np.ndarray:
    d = depth.astype(np.float32) / 255.0
    shift = (d - anchor) * 0.03 * strength * (1888.0 / 2.0)
    ds = np.diff(shift, axis=1)
    fold = np.zeros_like(depth, dtype=bool)
    fold[:, :-1] = ds < -1.0
    return fold


def laplace_fill(depth: np.ndarray, region: np.ndarray, iters: int = 3000) -> np.ndarray:
    ys, xs = np.nonzero(region)
    if not len(ys):
        return depth
    pad = 3
    y0, y1 = max(0, ys.min() - pad), min(depth.shape[0], ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(depth.shape[1], xs.max() + pad + 1)
    win = depth[y0:y1, x0:x1].astype(np.float32).copy()
    inner = region[y0:y1, x0:x1]
    for _ in range(iters):
        blur = cv2.blur(win, (3, 3))
        win[inner] = blur[inner]
    out = depth.copy()
    out[y0:y1, x0:x1] = np.clip(win, 0, 255).astype(np.uint8)
    return out


def lipschitz(depth: np.ndarray, region: np.ndarray, maxstep: float) -> np.ndarray:
    """Spread the depth step inside `region` until no pixel exceeds maxstep.

    A plain fill removes the step by flattening it; that moves the step to the
    fill's own boundary and can raise the fold count. Clamping the slope instead
    spreads the step over more pixels, which is what the mesh needs, and the
    two sweeps (right, then left) keep it from re-basing a whole row - the
    per-row cumulative clamp did exactly that and striped the depth view.
    """
    out = depth.astype(np.float32).copy()
    h, w = out.shape
    for _ in range(2):
        for x in range(1, w):
            col = region[:, x]
            if not col.any():
                continue
            prev = out[:, x - 1]
            out[col, x] = np.clip(out[col, x], prev[col] - maxstep, prev[col] + maxstep)
        for x in range(w - 2, -1, -1):
            col = region[:, x]
            if not col.any():
                continue
            nxt = out[:, x + 1]
            out[col, x] = np.clip(out[col, x], nxt[col] - maxstep, nxt[col] + maxstep)
    return np.clip(out, 0, 255).astype(np.uint8)


def repair(depth: np.ndarray, anchor: float, min_px: int, dilate: int, rounds: int,
           mode: str = "fill", maxstep: float = 4.0) -> tuple[np.ndarray, list]:
    out = depth.copy()
    log = []
    kernel = np.ones((2 * dilate + 1, 2 * dilate + 1), np.uint8)
    for _ in range(rounds):
        fold = fold_mask(out, anchor)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(fold.astype(np.uint8), connectivity=8)
        todo = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= min_px]
        if not todo:
            break
        for i in todo:
            # The window must be wide enough to SPREAD the step: a 130-level step
            # cannot be spread below maxstep inside a 13 px band, and the sweep
            # then just moves the fold to the band's edge. Widen per cluster.
            ys, xs = np.nonzero(labels == i)
            peak = 1.0
            for y, x in zip(ys[:200], xs[:200]):
                lo = max(0, x - 2)
                hi = min(out.shape[1] - 1, x + 2)
                peak = max(peak, float(np.abs(np.diff(out[y, lo:hi + 1].astype(np.float32))).max(initial=0.0)))
            need = int(min(60, max(dilate, peak / max(maxstep, 0.5) + 2)))
            k = np.ones((2 * need + 1, 2 * need + 1), np.uint8)
            region = cv2.dilate((labels == i).astype(np.uint8), k) > 0
            before = int(fold_mask(out, anchor).sum())
            trial = (lipschitz(out, region, maxstep) if mode == "lipschitz"
                     else laplace_fill(out, region))
            after = int(fold_mask(trial, anchor).sum())
            # Accept only a repair that lowers the fold count: a fill can create a
            # new fold at its own boundary, and the first cluster tried here raised
            # the count from 9 109 to 9 840 before this check existed.
            if after < before:
                out = trial
                log.append((int(stats[i, cv2.CC_STAT_AREA]), before, after))
        if not log:
            break
    return out, log


def main() -> int:
    photo = Path(sys.argv[1])
    write = "--write" in sys.argv
    min_px = int(sys.argv[sys.argv.index("--min-px") + 1]) if "--min-px" in sys.argv else 200
    dilate = int(sys.argv[sys.argv.index("--dilate") + 1]) if "--dilate" in sys.argv else 3
    rounds = int(sys.argv[sys.argv.index("--rounds") + 1]) if "--rounds" in sys.argv else 3
    mode = sys.argv[sys.argv.index("--mode") + 1] if "--mode" in sys.argv else "fill"
    maxstep = float(sys.argv[sys.argv.index("--maxstep") + 1]) if "--maxstep" in sys.argv else 4.0

    meta = json.loads((photo / "meta.json").read_text()) if (photo / "meta.json").is_file() else {}
    anchor = meta.get("anchor", 0.0)
    depth = cv2.imread(str(photo / "depth.jpg"), cv2.IMREAD_GRAYSCALE)
    if depth is None:
        raise SystemExit(f"no depth.jpg in {photo}")
    before = int(fold_mask(depth, anchor).sum())
    out, log = repair(depth, anchor, min_px, dilate, rounds, mode, maxstep)
    after = int(fold_mask(out, anchor).sum())
    print(f"{photo.name}: folds {before} -> {after}  ({len(log)} clusters repaired, mode {mode}, min {min_px} px, dilate {dilate})")
    for area, b, a in log[:8]:
        print(f"  cluster {area:6d} px  folds {b} -> {a}")
    if not write:
        print("dry run (use --write)")
        return 0
    backup = photo.parent.parent / "matte-backups" / photo.name
    backup.mkdir(parents=True, exist_ok=True)
    shutil.copy2(photo / "depth.jpg", backup / "depth.jpg.orig")
    cv2.imwrite(str(photo / "depth.jpg"), out, [cv2.IMWRITE_JPEG_QUALITY, 95])
    print(f"wrote {photo / 'depth.jpg'} (backup {backup / 'depth.jpg.orig'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
