"""Acceptance gate for one photo's 2.5D assets.

Reports the three numbers that decide whether a photo can ship:
  holes  - transparent pixels enclosed INSIDE a matte (the plate shows through)
  folds  - pixels where the warp reverses (ds/dx < -1 at strength 2)
  bare   - fold pixels that no matte covers: the ones that can show as sky

Exit code 1 when a threshold is exceeded, so a batch run stops instead of
shipping a known-broken photo.

Usage: qa.py <photo-dir> [--max-bare 500] [--max-holes 0] [--json]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

MAX_BARE = 500
MIN_CLUSTER = 30
MAX_HOLES = 0


def measure(folder: Path) -> dict:
    meta = json.loads((folder / "meta.json").read_text()) if (folder / "meta.json").is_file() else {}
    depth = cv2.imread(str(folder / "depth.jpg"), cv2.IMREAD_GRAYSCALE)
    if depth is None:
        return {"photo": folder.name, "error": "no depth.jpg"}
    h, w = depth.shape
    cover = np.zeros((h, w), bool)
    holes = 0
    worst = (0, "")
    masks = sorted(folder.glob("mask*.png"), key=lambda p: int(p.stem[4:]))
    for m in masks:
        img = cv2.imread(str(m), cv2.IMREAD_UNCHANGED)
        if img is None:
            continue
        if img.ndim == 3:
            img = img[..., -1]
        if img.shape != (h, w):
            img = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
        cover |= img >= 128
        # Enclosed transparent pixels: flood the transparent area from the border
        # on a padded copy. The padding must carry the MATTE (1 = opaque, 0 = clear),
        # not zeros - a zero image floods as a whole and reports no holes at all,
        # which silently turned this gate into a no-op.
        pad = np.zeros((h + 2, w + 2), np.uint8)
        pad[1:-1, 1:-1] = (img > 0).astype(np.uint8)
        flood = pad.copy()
        cv2.floodFill(flood, np.zeros((h + 4, w + 4), np.uint8), (0, 0), 2)
        enclosed = (flood[1:-1, 1:-1] == 0) & (img == 0)
        n = int(enclosed.sum())
        holes += n
        if n > worst[0]:
            worst = (n, m.name)

    # Matte boundaries must sit on a real scene edge: a matte whose contour runs
    # through flat colour drags the background with its subject ("halo"). Measured
    # as mean |grad scene| on the contour / the frame's mean |grad|.
    scene = cv2.imread(str(folder / "scene.jpg"), cv2.IMREAD_COLOR)
    ratios = []
    if scene is not None:
        grey = scene.astype(np.float32).mean(axis=2)
        gx = cv2.Sobel(grey, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(grey, cv2.CV_32F, 0, 1, ksize=3)
        grad = cv2.magnitude(gx, gy)
        frame = float(grad.mean())
        for m in masks:
            img = cv2.imread(str(m), cv2.IMREAD_UNCHANGED)
            if img is None:
                continue
            if img.ndim == 3:
                img = img[..., -1]
            if img.shape != grad.shape:
                img = cv2.resize(img, (grad.shape[1], grad.shape[0]), interpolation=cv2.INTER_NEAREST)
            binary = img >= 128
            k = np.ones((3, 3), np.uint8)
            c = binary & ~(cv2.erode(binary.astype(np.uint8), k) > 0)
            if c.sum() > 20 and frame > 0:
                ratios.append(float(grad[c].mean() / frame))

    d = depth.astype(np.float32) / 255.0
    shift = (d - meta.get("anchor", 0.0)) * 0.03 * 2.0 * (1888.0 / 2.0)
    ds = np.diff(shift, axis=1)
    fold = np.zeros_like(cover)
    fold[:, :-1] = ds < -1.0
    # A JPEG-quantised depth map produces isolated single-pixel crossings that are
    # invisible. Count only clusters >= MIN_CLUSTER px: on a repaired map the raw
    # count read 6 427 while the visible cluster area was 1 982, and on the
    # untouched map 9 109 vs 8 413.
    n, labels, stats, _ = cv2.connectedComponentsWithStats(fold.astype(np.uint8), connectivity=8)
    keep = np.zeros_like(fold)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= MIN_CLUSTER:
            keep |= labels == i
    weak = [r for r in ratios if r < 1.0]
    return {"photo": folder.name, "masks": len(masks), "holes": holes,
            "matte_edges_min": round(min(ratios), 2) if ratios else None,
            "matte_edges_weak": len(weak),
            "worst_hole_mask": worst[1], "folds": int(fold.sum()),
            "folds_clustered": int(keep.sum()),
            "bare_folds": int((keep & ~cover).sum()),
            "coverage": round(float(cover.mean()) * 100, 1)}


def main() -> int:
    folder = Path(sys.argv[1])
    as_json = "--json" in sys.argv
    max_bare = int(sys.argv[sys.argv.index("--max-bare") + 1]) if "--max-bare" in sys.argv else MAX_BARE
    max_holes = int(sys.argv[sys.argv.index("--max-holes") + 1]) if "--max-holes" in sys.argv else MAX_HOLES
    r = measure(folder)
    if as_json:
        print(json.dumps(r))
    else:
        print(f"{r['photo']}: masks {r.get('masks')} holes {r.get('holes')} "
              f"edge-min {r.get('matte_edges_min')} weak {r.get('matte_edges_weak')} "
              f"folds {r.get('folds_clustered')} (raw {r.get('folds')}) "
              f"bare {r.get('bare_folds')} cover {r.get('coverage')}%")
    bad = r.get("holes", 0) > max_holes or r.get("bare_folds", 0) > max_bare
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
