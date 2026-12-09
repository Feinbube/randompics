"""DIAGNOSTIC ONLY - measured to be a dead end, kept for the numbers it prints.

Running it on 20250427-134006 gave gains of 3-14 % and mostly chose k=+1 (grow),
which raises the metric by construction rather than by finding a real edge. The
halo it was meant to cure survives: hard-thresholding the same masks changed the
frame's left-right movement not at all (37.49 vs 37.42), and neither a 2x sharper
depth map (59.09 -> 57.10 in the silhouette band) nor dropping the four weak
mattes (0.75 % of pixels) moved it. Use it to report edge strength; do not --write.
---
Snap a matte boundary onto the scene's real edge.

A matte whose contour sits on flat colour drags whatever is behind it: the
background moves with the subject ("halo", "leaves move with the mammoth"). The
cause is a segmentation boundary that is a few pixels off, not a wrong object.

For each matte this measures the mean |grad| of the scene ON the contour for a
range of erosions/dilations and picks the offset with the strongest edge. It is
applied only when the gain is large enough and the offset is small, so a matte
that is already on its edge is left untouched.

Usage: snap_mattes.py <photo-dir> [--write] [--max-shift 4] [--min-gain 0.20]
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

MAX_SHIFT = 4
MIN_GAIN = 0.20


def scene_gradient(scene: np.ndarray) -> np.ndarray:
    grey = scene.astype(np.float32).mean(axis=2)
    gx = cv2.Sobel(grey, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(grey, cv2.CV_32F, 0, 1, ksize=3)
    return cv2.magnitude(gx, gy)


def contour(binary: np.ndarray) -> np.ndarray:
    """Pixels of the matte that touch the outside (1 px band)."""
    k = np.ones((3, 3), np.uint8)
    return binary & ~(cv2.erode(binary.astype(np.uint8), k) > 0)


def edge_strength(grad: np.ndarray, binary: np.ndarray) -> float:
    c = contour(binary)
    return float(grad[c].mean()) if c.any() else 0.0


def shifted(binary: np.ndarray, k: int) -> np.ndarray:
    if k == 0:
        return binary
    size = 2 * abs(k) + 1
    ker = np.ones((size, size), np.uint8)
    if k > 0:      # grow
        return cv2.dilate(binary.astype(np.uint8), ker) > 0
    return cv2.erode(binary.astype(np.uint8), ker) > 0


def snap(mask: np.ndarray, grad: np.ndarray, frame_mean: float,
         max_shift: int, min_gain: float) -> tuple[np.ndarray, dict]:
    binary = mask >= 128
    base = edge_strength(grad, binary)
    best_k, best = 0, base
    for k in range(-max_shift, max_shift + 1):
        if k == 0:
            continue
        cand = shifted(binary, k)
        if not cand.any():
            continue
        s = edge_strength(grad, cand)
        if s > best:
            best, best_k = s, k
    gain = (best - base) / max(base, 1e-6)
    info = {"shift": best_k, "before": round(base / frame_mean, 2),
            "after": round(best / frame_mean, 2), "gain": round(gain, 3)}
    if best_k == 0 or gain < min_gain:
        return mask, info
    new_binary = shifted(binary, best_k)
    soft = cv2.GaussianBlur(new_binary.astype(np.float32), (0, 0), 1.0)
    out = np.clip(soft, 0, 1) * 255.0
    # Inside the new contour keep any opacity the original had; outside it, let the
    # ramp win (a shrink must actually remove the pixels it dropped).
    out = np.where(new_binary, np.maximum(out, mask), np.minimum(out, mask))
    return out.astype(np.uint8), info


def main() -> int:
    photo = Path(sys.argv[1])
    write = "--write" in sys.argv
    max_shift = int(sys.argv[sys.argv.index("--max-shift") + 1]) if "--max-shift" in sys.argv else MAX_SHIFT
    min_gain = float(sys.argv[sys.argv.index("--min-gain") + 1]) if "--min-gain" in sys.argv else MIN_GAIN
    scene = cv2.imread(str(photo / "scene.jpg"), cv2.IMREAD_COLOR)
    if scene is None:
        raise SystemExit(f"no scene.jpg in {photo}")
    grad = scene_gradient(scene)
    frame_mean = float(grad.mean())
    masks = sorted(photo.glob("mask*.png"), key=lambda p: int(p.stem[4:]))
    out_masks, rows = [], []
    for m in masks:
        img = cv2.imread(str(m), cv2.IMREAD_UNCHANGED)
        if img is None:
            continue
        if img.ndim == 3:
            img = img[..., -1]
        if img.shape != grad.shape:
            img = cv2.resize(img, (grad.shape[1], grad.shape[0]), interpolation=cv2.INTER_LINEAR)
        new, info = snap(img, grad, frame_mean, max_shift, min_gain)
        out_masks.append((m, new))
        rows.append((m.name, info))
    print(f"{photo.name}: {len(rows)} mattes (frame mean |grad| {frame_mean:.1f})")
    for name, info in rows:
        moved = "moved" if info["shift"] else "kept"
        print(f"  {name:<10} {moved:6s} k={info['shift']:+d}  edge {info['before']}x -> {info['after']}x "
              f"gain {info['gain']:+.0%}")
    if not write:
        print("dry run (use --write)")
        return 0
    changed = [n for n, i in rows if i["shift"]]
    if not changed:
        print("nothing to write")
        return 0
    backup = photo.parent.parent / "matte-backups" / photo.name
    backup.mkdir(parents=True, exist_ok=True)
    for m, img in out_masks:
        if m.name in changed:
            shutil.copy2(m, backup / f"{m.name}.prerun")
            cv2.imwrite(str(m), img, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    print(f"wrote {len(changed)} masks (backup {backup})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
