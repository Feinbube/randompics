#!/usr/bin/env python3
"""Local review pass over the stereo originals.

Two signals, both computed on this machine (no cloud, no vision model):

- faces: OpenCV YuNet (fallback Haar cascade) on the left eye, so the admin can
  publish the people-free photos in one go.
- too_close: stereo disparity of the central region. Content nearer than the
  comfortable fusion range has a large disparity; flagged photos are the ones
  that cannot be viewed correctly.

Output: /srv/randompics/analysis.json (admin reads it; private).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402  (disparity_range + SGBM settings)

import paths as _paths

REPO = Path(__file__).resolve().parent.parent
DEFAULT_OUT = Path("/srv/randompics/analysis.json")
MODEL = Path.home() / "artifacts/randompics/models/face_detection_yunet_2023mar.onnx"

FACE_WIDTH = 1600        # detection resolution for the left eye
FACE_MIN_PX = 26         # ignore anything smaller than this at FACE_WIDTH
NEAR_WIDTH = 960         # stereo working width per eye
NEAR_REGION = 0.60       # central fraction of the frame
NEAR_DISPARITY = 30.0    # px at NEAR_WIDTH -> far outside the fusion comfort zone
NEAR_MEDIAN = 18.0       # median central disparity that only close content reaches
NEAR_P90 = 45.0          # sparse reflection artefacts raise p90, not the median
NEAR_FRACTION = 0.25     # ... but a real close subject also covers a large share


def face_detector():
    if MODEL.is_file():
        try:
            return "yunet", cv2.FaceDetectorYN.create(str(MODEL), "", (FACE_WIDTH, FACE_WIDTH),
                                                      score_threshold=0.6, nms_threshold=0.3)
        except cv2.error:
            pass
    cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    return "haar", cv2.CascadeClassifier(str(cascade_path))


def detect_faces(left: np.ndarray) -> dict:
    height, width = left.shape[:2]
    scale = FACE_WIDTH / float(width)
    small = cv2.resize(left, (FACE_WIDTH, max(1, int(round(height * scale)))))
    kind, detector = DETECTOR
    boxes: list[list[int]] = []
    if kind == "yunet":
        detector.setInputSize((small.shape[1], small.shape[0]))
        _, faces = detector.detect(small)
        if faces is not None:
            for row in faces:
                x, y, w, h = (int(round(v)) for v in row[:4])
                if w >= FACE_MIN_PX and row[-1] >= 0.6:
                    boxes.append([int(x / scale), int(y / scale), int(w / scale), int(h / scale)])
    else:
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        found = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5,
                                          minSize=(FACE_MIN_PX, FACE_MIN_PX))
        for x, y, w, h in found:
            boxes.append([int(x / scale), int(y / scale), int(w / scale), int(h / scale)])
    widest = max((box[2] for box in boxes), default=0)
    return {"count": len(boxes), "max_width": widest, "boxes": boxes[:20]}


def stereo_metrics(left: np.ndarray, right: np.ndarray) -> dict:
    height, width = left.shape[:2]
    scale = NEAR_WIDTH / float(width)
    size = (NEAR_WIDTH, max(1, int(round(height * scale))))
    small_left = cv2.resize(left, size)
    small_right = cv2.resize(right, size)
    gl = cv2.cvtColor(small_left, cv2.COLOR_BGR2GRAY)
    gr = cv2.cvtColor(small_right, cv2.COLOR_BGR2GRAY)
    # The search range must be measured at the working scale, not on the 7680 px pair.
    lo, span = render.disparity_range(small_left, small_right)
    matcher = cv2.StereoSGBM_create(
        minDisparity=lo, numDisparities=span, blockSize=7,
        P1=8 * 3 * 49, P2=32 * 3 * 49, disp12MaxDiff=1, uniquenessRatio=10,
        speckleWindowSize=60, speckleRange=2, preFilterCap=31,
        mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY,
    )
    disp = matcher.compute(gl, gr).astype(np.float32) / 16.0
    h, w = disp.shape
    y0, y1 = int(h * (1 - NEAR_REGION) / 2), int(h * (1 + NEAR_REGION) / 2)
    x0, x1 = int(w * (1 - NEAR_REGION) / 2), int(w * (1 + NEAR_REGION) / 2)
    centre = disp[y0:y1, x0:x1]
    valid = centre > (lo + 0.5)
    if not valid.any():
        return {"p95": 0.0, "fraction": 0.0, "too_close": False, "valid": 0.0}
    values = centre[valid]
    p50, p75, p90, p95 = (float(np.percentile(values, q)) for q in (50, 75, 90, 95))
    fraction = float((values >= NEAR_DISPARITY).mean())
    too_close = bool(p50 >= NEAR_MEDIAN
                     or (p90 >= NEAR_P90 and fraction >= NEAR_FRACTION))
    return {
        "p50": round(p50, 2),
        "p75": round(p75, 2),
        "p90": round(p90, 2),
        "p95": round(p95, 2),
        "fraction": round(fraction, 4),
        "too_close": too_close,
        "valid": round(float(valid.mean()), 3),
    }


def analyse_one(path_str: str) -> tuple[str, dict]:
    path = Path(path_str)
    image = cv2.imread(str(path))
    if image is None:
        stem = path.stem[3:] if path.stem.startswith("SV_") else path.stem
        return stem.replace("_", "-"), {"error": "unreadable"}
    height, width = image.shape[:2]
    half = width // 2
    left, right = image[:, :half], image[:, half:]
    try:
        faces = detect_faces(left)
    except cv2.error as error:
        faces = {"count": 0, "max_width": 0, "boxes": [], "error": str(error)}
    try:
        near = stereo_metrics(left, right)
    except (cv2.error, ValueError) as error:
        near = {"p95": 0.0, "fraction": 0.0, "too_close": False, "valid": 0.0, "error": str(error)}
    gray = cv2.cvtColor(cv2.resize(left, (NEAR_WIDTH, max(1, int(round(height * NEAR_WIDTH / width))))),
                        cv2.COLOR_BGR2GRAY)
    blur = round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1)
    photo_id = path.stem[3:].replace("_", "-") if path.stem.startswith("SV_") else path.stem
    return photo_id, {"faces": faces, "near": near, "blur": blur}


DETECTOR = ("none", None)


def init_worker() -> None:
    global DETECTOR
    DETECTOR = face_detector()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=_paths.SOURCE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    files = sorted(args.source.glob("SV_*.jpg"))
    if args.limit:
        files = files[: args.limit]
    if not files:
        print(f"no SV_*.jpg under {args.source}", file=sys.stderr)
        return 1

    started = time.time()
    results: dict[str, dict] = {}
    with ProcessPoolExecutor(max_workers=args.workers, initializer=init_worker) as pool:
        for index, (photo_id, data) in enumerate(pool.map(analyse_one, map(str, files)), 1):
            results[photo_id] = data
            if index % 100 == 0:
                print(f"{index}/{len(files)} …", flush=True)
    payload = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model": "yunet" if MODEL.is_file() else "haar",
        "params": {"near_disparity": NEAR_DISPARITY, "near_median": NEAR_MEDIAN,
                   "near_p90": NEAR_P90, "near_fraction": NEAR_FRACTION,
                   "near_width": NEAR_WIDTH, "region": NEAR_REGION},
        "photos": results,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_name(f".{args.out.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(args.out)
    people = sum(1 for row in results.values() if row.get("faces", {}).get("count"))
    too_close = sum(1 for row in results.values() if row.get("near", {}).get("too_close"))
    blurry = sum(1 for row in results.values() if row.get("blur", 999) < 200)
    print(f"{len(results)} photos in {time.time() - started:.0f}s · "
          f"{people} with faces · {too_close} too close · {blurry} soft · {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
