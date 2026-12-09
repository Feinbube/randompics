"""Apply the enclosed-hole fill to every public photo, with before/after numbers.

Mask-only edit: an enclosed transparent region becomes opaque. No render, no
plate, no depth touched. Writes a JSONL report and prints a summary.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hermes/projects/randompics/pipeline")
import cv2  # noqa: E402
import numpy as np  # noqa: E402
import qa  # noqa: E402
import repair_mattes as rm  # noqa: E402

BUILD = Path("/home/hermes/projects/randompics/build/photos")
DRY = "--dry" in sys.argv
report = Path("/tmp/hole_fill.jsonl")

total_before = total_after = 0
changed = 0
rows = []
with report.open("w") as out:
    for folder in sorted(p for p in BUILD.iterdir() if p.is_dir()):
        before = qa.measure(folder)["holes"]
        if before == 0:
            continue
        touched = 0
        for m in sorted(folder.glob("mask*.png"), key=lambda p: int(p.stem[4:])):
            img = cv2.imread(str(m), cv2.IMREAD_UNCHANGED)
            if img is None:
                continue
            if img.ndim == 3:
                img = img[..., -1]
            new, filled = rm.fill_enclosed_holes(img, min_px=1)
            if filled:
                touched += filled
                if not DRY:
                    cv2.imwrite(str(m), new, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        after = qa.measure(folder)["holes"] if not DRY else before
        total_before += before
        total_after += after
        changed += 1 if touched else 0
        rows.append({"photo": folder.name, "before": before, "filled": touched, "after": after})
        out.write(json.dumps(rows[-1]) + "\n")
        print(f"{folder.name}: holes {before} -> {after} (filled {touched})", flush=True)

print(f"\nphotos touched: {changed}  holes {total_before} -> {total_after}"
      + ("  (DRY RUN, nothing written)" if DRY else ""))
left = [r for r in rows if r["after"] > 0]
if left:
    print("still above zero:", ", ".join(f"{r['photo']}={r['after']}" for r in left[:10]))
