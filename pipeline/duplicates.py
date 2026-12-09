"""Detect burst duplicates across the stereo originals with ORB matching.

The 64-bit dHash only sees coarse luminance structure, so re-framed shots of
the same subject slip through. ORB keypoints plus Lowe's ratio test compare the
actual scene content: a real burst pair lands around 300-480 good matches,
while different shots of the same enclosure stay well below 200.

Writes {"generated", "params", "groups": [[id, ...], ...]} for the admin's
"best of a duplicate group" selection. Run with the sbs3d venv.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

FEATURE_WIDTH = 960
ORB_FEATURES = 700
RATIO = 0.75
DEFAULT_MIN_GOOD = 200
DEFAULT_GAP = 300


def photo_id(path: Path) -> str:
    stem = path.stem[3:] if path.stem.startswith("SV_") else path.stem
    return stem.replace("_", "-")


def shot_seconds(identity: str) -> float | None:
    try:
        return datetime.strptime(identity[:15], "%Y%m%d-%H%M%S").timestamp()
    except ValueError:
        return None


def extract(path: str) -> tuple[str, np.ndarray | None]:
    image = cv2.imread(path)
    if image is None:
        return photo_id(Path(path)), None
    height, width = image.shape[:2]
    left = image[:, : width // 2] if width >= 3000 else image
    gray = cv2.cvtColor(left, cv2.COLOR_BGR2GRAY)
    scale = FEATURE_WIDTH / float(gray.shape[1])
    gray = cv2.resize(gray, (FEATURE_WIDTH, max(1, int(round(gray.shape[0] * scale)))))
    orb = cv2.ORB_create(nfeatures=ORB_FEATURES, fastThreshold=12)
    _keypoints, descriptors = orb.detectAndCompute(gray, None)
    return photo_id(Path(path)), descriptors


def good_matches(matcher: cv2.BFMatcher, first: np.ndarray, second: np.ndarray) -> int:
    pairs = matcher.knnMatch(first, second, k=2)
    return sum(1 for best, runner_up in pairs if best.distance < RATIO * runner_up.distance)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--min-good", type=int, default=DEFAULT_MIN_GOOD)
    parser.add_argument("--gap", type=int, default=DEFAULT_GAP,
                        help="max seconds between shots of one burst")
    args = parser.parse_args()

    files = sorted(args.source.glob("SV_*.jpg"))
    if not files:
        print(f"no SV_*.jpg under {args.source}", file=sys.stderr)
        return 1

    started = time.time()
    features: dict[str, np.ndarray] = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for identity, descriptors in pool.map(extract, [str(path) for path in files]):
            features[identity] = descriptors
    print(f"{len(features)} features in {time.time() - started:.0f}s", flush=True)

    timed = [(shot_seconds(identity), identity) for identity in features]
    timed = [item for item in timed if item[0] is not None]
    timed.sort()

    parent = {identity: identity for _seconds, identity in timed}

    def find(identity: str) -> str:
        while parent[identity] != identity:
            parent[identity] = parent[parent[identity]]
            identity = parent[identity]
        return identity

    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    checked = joined = 0
    for index, (when, identity) in enumerate(timed):
        first = features[identity]
        if first is None:
            continue
        for later_when, other in timed[index + 1:]:
            if later_when - when > args.gap:
                break
            second = features[other]
            if second is None:
                continue
            checked += 1
            if good_matches(matcher, first, second) >= args.min_good:
                parent[find(identity)] = find(other)
                joined += 1
    print(f"{checked} pairs checked, {joined} duplicate links in "
          f"{time.time() - started:.0f}s", flush=True)

    groups: dict[str, list[str]] = {}
    for _seconds, identity in timed:
        groups.setdefault(find(identity), []).append(identity)
    members = sorted((sorted(group) for group in groups.values() if len(group) > 1),
                     key=lambda group: group[0])

    args.out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "params": {"min_good": args.min_good, "gap": args.gap,
                   "ratio": RATIO, "features": ORB_FEATURES, "width": FEATURE_WIDTH},
        "groups": members,
    }
    args.out.write_text(json.dumps(payload, indent=1) + "\n")
    photos = sum(len(group) for group in members)
    print(f"{len(members)} groups, {photos} photos -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
