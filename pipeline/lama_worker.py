#!/usr/bin/env python3
"""LaMa background-plate batch, runs on the Windows desktop GPU.

Input (flat job dir):  <id>__scene.jpg, <id>__depth.png, <id>__mask.png
Output (flat out dir): <id>__scene-bg.jpg (same size as the scene),
                       <id>__depth-bg.jpg (same size as the depth input)

The plate removes every object band from the scene and the depth map with one
LaMa fill each, so render.py can rebuild the layered 2.5D assets from these
files instead of the local Telea pass. Existing outputs are skipped, so a
dropped connection only costs the remainder.

Run with the venv that has torch + simple-lama-inpainting:
  C:\\Users\\Frank\\gaia\\lama-venv\\Scripts\\python.exe lama_worker.py <jobs> <out>
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from simple_lama_inpainting import SimpleLama


def fill(lama, image: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """LaMa fill; returns BGR (colour input) or 2-D grey (depth input)."""
    grey = image.ndim == 2
    rgb = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB) if grey else image
    filled = lama(Image.fromarray(cv2.cvtColor(rgb, cv2.COLOR_BGR2RGB)),
                  Image.fromarray(mask))
    out = cv2.cvtColor(np.array(filled), cv2.COLOR_RGB2BGR)
    return cv2.cvtColor(out, cv2.COLOR_BGR2GRAY) if grey else out


def source_for(jobs: Path, pid: str, stem: str) -> Path | None:
    for ext in (".png", ".jpg"):
        path = jobs / f"{pid}__{stem}{ext}"
        if path.exists():
            return path
    return None


def main() -> None:
    jobs = Path(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    ids = sorted(p.name[: -len("__scene.jpg")] for p in jobs.glob("*__scene.jpg"))
    lama = SimpleLama()
    print(f"lama ready device={lama.device} jobs={len(ids)}", flush=True)
    started = time.time()
    made = 0
    for index, pid in enumerate(ids, 1):
        scene_out = out / f"{pid}__scene-bg.jpg"
        depth_out = out / f"{pid}__depth-bg.jpg"
        if scene_out.exists() and depth_out.exists():
            continue
        scene = cv2.imread(str(source_for(jobs, pid, "scene") or ""), cv2.IMREAD_COLOR)
        mask = cv2.imread(str(source_for(jobs, pid, "mask") or ""), cv2.IMREAD_GRAYSCALE)
        depth = cv2.imread(str(source_for(jobs, pid, "depth") or ""), cv2.IMREAD_GRAYSCALE)
        if scene is None or mask is None or depth is None:
            print(f"[{index}/{len(ids)}] {pid} MISSING-FILE", flush=True)
            continue
        height, width = scene.shape[:2]
        if mask.shape[:2] != (height, width):
            mask = cv2.resize(mask, (width, height), interpolation=cv2.INTER_NEAREST)
        mask = ((mask > 127).astype(np.uint8)) * 255
        scene_bg = fill(lama, scene, mask)
        cv2.imwrite(str(scene_out), scene_bg, [cv2.IMWRITE_JPEG_QUALITY, 86])
        depth_mask = mask
        if depth.shape[:2] != (height, width):
            depth_mask = cv2.resize(mask, (depth.shape[1], depth.shape[0]),
                                    interpolation=cv2.INTER_NEAREST)
        depth_bg = fill(lama, depth, depth_mask)
        cv2.imwrite(str(depth_out), depth_bg, [cv2.IMWRITE_JPEG_QUALITY, 85])
        made += 1
        if index % 10 == 0 or index == len(ids):
            elapsed = time.time() - started
            print(f"[{index}/{len(ids)}] {pid} ok {elapsed:.0f}s "
                  f"({elapsed / max(made, 1):.2f}s/photo)", flush=True)
    print(f"done new={made} total={len(ids)}", flush=True)


if __name__ == "__main__":
    main()
