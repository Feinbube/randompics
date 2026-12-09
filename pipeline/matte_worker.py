#!/usr/bin/env python3
"""Per-object alpha mattes, runs on the Windows desktop GPU.

Input (flat job dir):  <id>__scene.jpg, <id>__mask1.png .. <id>__maskN.png
Output (flat out dir): <id>__alpha1.png .. <id>__alphaN.png (scene resolution)

The renderer's object mattes come from a depth segmentation, so their edges are
a synthetic 1.5 px feather around a depth region - no hair, no branch tips, no
translucent plastic. This worker replaces that edge with a learned alpha: the
depth region becomes a trimap (definite inside, definite outside, a band of
"unknown"), and ViTMatte solves the band from the RGB pixels.

Existing outputs are skipped, so a dropped connection only costs the remainder.

Run with the venv that has torch + transformers:
  C:\\Users\\Frank\\gaia\\matte-venv\\Scripts\\python.exe matte_worker.py <jobs> <out>

``--probe`` prints what this machine can actually do and exits.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np

MODEL = "hustvl/vitmatte-small-composition-1k"
MAX_SIDE = 1024          # inference resolution cap; alpha is upscaled back
BAND = 14                # px of "unknown" around the depth edge, at scene scale
MARGIN = 48              # context kept around the object bbox
HOLE_MAX = 8000          # px: enclosed over-cuts up to this size are filled


def probe() -> int:
    import torch
    print("torch", torch.__version__, "cuda", torch.cuda.is_available())
    try:
        import transformers
        from transformers import VitMatteForImageMatting  # noqa: F401
        print("transformers", transformers.__version__, "VitMatte OK")
    except Exception as exc:  # noqa: BLE001 - the probe must report, not raise
        print("transformers/VitMatte MISSING:", exc)
        return 1
    return 0


def load_model():
    import torch
    from transformers import VitMatteForImageMatting, VitMatteImageProcessor

    processor = VitMatteImageProcessor.from_pretrained(MODEL)
    model = VitMatteForImageMatting.from_pretrained(MODEL)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device).eval()
    return processor, model, device


def trimap_for(binary: np.ndarray, band: int) -> np.ndarray:
    """0 = definite background, 128 = unknown, 255 = definite foreground."""
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (band * 2 + 1, band * 2 + 1))
    inner = cv2.erode(binary, k)
    outer = cv2.dilate(binary, k)
    tri = np.full(binary.shape, 128, np.uint8)
    tri[outer == 0] = 0
    tri[inner > 0] = 255
    return tri


def matte_one(processor, model, device, scene_bgr: np.ndarray, mask_small: np.ndarray,
              band: int) -> np.ndarray:
    """Alpha (0..255, scene resolution) for one object."""
    import torch

    height, width = scene_bgr.shape[:2]
    mask = cv2.resize(mask_small, (width, height), interpolation=cv2.INTER_LINEAR)
    binary = (mask > 127).astype(np.uint8) * 255
    if int(binary.sum()) == 0:
        return np.zeros((height, width), np.uint8)

    grow = band * 4
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow * 2 + 1, grow * 2 + 1))
    region = cv2.dilate(binary, k)
    ys, xs = np.nonzero(region)
    y0 = max(int(ys.min()) - MARGIN, 0)
    y1 = min(int(ys.max()) + MARGIN + 1, height)
    x0 = max(int(xs.min()) - MARGIN, 0)
    x1 = min(int(xs.max()) + MARGIN + 1, width)

    crop = scene_bgr[y0:y1, x0:x1]
    tri = trimap_for(binary, band)[y0:y1, x0:x1]

    scale = min(1.0, MAX_SIDE / max(crop.shape[:2]))
    if scale < 1.0:
        size = (max(int(round(crop.shape[1] * scale)), 32), max(int(round(crop.shape[0] * scale)), 32))
        crop_in = cv2.resize(crop, size, interpolation=cv2.INTER_AREA)
        tri_in = cv2.resize(tri, size, interpolation=cv2.INTER_NEAREST)
    else:
        crop_in, tri_in = crop, tri

    rgb = cv2.cvtColor(crop_in, cv2.COLOR_BGR2RGB)
    inputs = processor(images=rgb, trimaps=tri_in, return_tensors="pt").to(device)
    with torch.no_grad():
        alpha = model(**inputs).alphas[0, 0]
    alpha = alpha.float().cpu().numpy()
    # The processor pads the right/bottom edge to a multiple of 32.
    alpha = alpha[: tri_in.shape[0], : tri_in.shape[1]]
    # A wide soft alpha is wrong for this renderer: the plate behind an object is
    # an inpainted guess, so every pixel below 1.0 inside a subject lets a smear
    # of that guess through (measured 10 % of the foreground on a statue, 27 % on
    # a conference shot). The learned matte is used for WHERE the edge runs, not
    # for a translucent interior: collapse it to a narrow ramp, then anti-alias.
    alpha = np.clip((alpha - 0.35) / 0.30, 0.0, 1.0)
    alpha = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    alpha = cv2.GaussianBlur(alpha, (0, 0), 1.2)
    if alpha.shape != crop.shape[:2]:
        alpha = cv2.resize(alpha, (crop.shape[1], crop.shape[0]), interpolation=cv2.INTER_LINEAR)

    full = np.zeros((height, width), np.uint8)
    full[y0:y1, x0:x1] = alpha
    # Outside the trimap the answer is known exactly; the network's own value
    # there is only as good as its padding, so pin it.
    tri_full = trimap_for(binary, band)
    full[tri_full == 0] = 0
    full[tri_full == 255] = 255
    # An enclosed patch the depth region calls object but the alpha calls
    # background shows the plate's inpaint through the subject (a soft blue
    # smear, the defect this stage exists to remove). Keep the old renderer's
    # rule: fill small enclosed holes, leave anything open to the frame border.
    inv = (full < 128).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(inv, 8)
    for index in range(1, count):
        x, y, box_w, box_h, area = stats[index]
        if area > HOLE_MAX or x == 0 or y == 0 or x + box_w >= width or y + box_h >= height:
            continue
        inside = labels == index
        if (binary[inside] > 0).mean() < 0.8:   # a real depth gap, not an over-cut
            continue
        full[inside] = 255
    return full


def main() -> int:
    if "--probe" in sys.argv:
        return probe()
    jobs = Path(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    ids = sorted(p.name[: -len("__scene.jpg")] for p in jobs.glob("*__scene.jpg"))
    processor, model, device = load_model()
    print(f"vitmatte ready device={device} jobs={len(ids)}", flush=True)
    started = time.time()
    made = 0
    for index, pid in enumerate(ids, 1):
        masks = sorted(jobs.glob(f"{pid}__mask*.png"))
        want = [out / f"{pid}__alpha{i}.png" for i in range(1, len(masks) + 1)]
        if masks and all(p.exists() for p in want):
            continue
        scene = cv2.imread(str(jobs / f"{pid}__scene.jpg"), cv2.IMREAD_COLOR)
        if scene is None or not masks:
            print(f"[{index}/{len(ids)}] {pid} MISSING-FILE", flush=True)
            continue
        ok = 0
        for i, mask_path in enumerate(masks, 1):
            mask = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
            if mask is None:
                continue
            alpha = matte_one(processor, model, device, scene, mask, BAND)
            cv2.imwrite(str(out / f"{pid}__alpha{i}.png"), alpha, [cv2.IMWRITE_PNG_COMPRESSION, 9])
            ok += 1
        made += 1
        if index % 10 == 0 or index == len(ids):
            elapsed = time.time() - started
            print(f"[{index}/{len(ids)}] {pid} {ok} matte(s) {elapsed:.0f}s "
                  f"({elapsed / max(made, 1):.2f}s/photo)", flush=True)
    print(f"done new={made} total={len(ids)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
