"""Apply the depth repair to the worst fold photos, one photo at a time.

For each photo: measure, run the repair in memory, measure again, and write only
when the clustered fold count drops by at least MIN_GAIN. Writes a JSONL report.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hermes/projects/randompics/pipeline")
import cv2  # noqa: E402
import numpy as np  # noqa: E402
import qa  # noqa: E402
import repair_depth as rd  # noqa: E402

BUILD = Path("/home/hermes/projects/randompics/build/photos")
LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 25
MIN_GAIN = 0.30
report = Path("/tmp/fold_repair.jsonl")

# rank by clustered folds
ranked = []
for folder in sorted(p for p in BUILD.iterdir() if p.is_dir()):
    r = qa.measure(folder)
    ranked.append((r.get("folds_clustered", 0), folder))
ranked.sort(key=lambda t: -t[0])
targets = [f for n, f in ranked if n > 0][:LIMIT]

print(f"repairing {len(targets)} photos (top by clustered folds)", flush=True)
rows = []
with report.open("w") as out:
    for folder in targets:
        meta = json.loads((folder / "meta.json").read_text()) if (folder / "meta.json").is_file() else {}
        anchor = meta.get("anchor", 0.0)
        depth = cv2.imread(str(folder / "depth.jpg"), cv2.IMREAD_GRAYSCALE)
        if depth is None:
            continue
        before = qa.measure(folder)
        out_depth, log = rd.repair(depth, anchor, min_px=150, dilate=4, rounds=4,
                                   mode="lipschitz", maxstep=4.0)
        # measure the candidate without touching the tree
        tmp = folder / "depth.candidate.jpg"
        cv2.imwrite(str(tmp), out_depth, [cv2.IMWRITE_JPEG_QUALITY, 95])
        cand = qa.measure(folder.parent / folder.name) if False else None
        # qa reads depth.jpg, so swap briefly: measure the candidate by hand
        d = out_depth.astype(np.float32) / 255.0
        shift = (d - anchor) * 0.03 * 2.0 * (1888.0 / 2.0)
        ds = np.diff(shift, axis=1)
        fold = np.zeros(depth.shape, bool)
        fold[:, :-1] = ds < -1.0
        n, labels, stats, _ = cv2.connectedComponentsWithStats(fold.astype(np.uint8), connectivity=8)
        clustered = int(sum(stats[i, cv2.CC_STAT_AREA] for i in range(1, n)
                            if stats[i, cv2.CC_STAT_AREA] >= 30))
        tmp.unlink(missing_ok=True)
        gain = 1 - clustered / max(before["folds_clustered"], 1)
        row = {"photo": folder.name, "before": before["folds_clustered"], "after": clustered,
               "gain": round(gain, 3), "clusters": len(log)}
        rows.append(row)
        if gain >= MIN_GAIN and clustered < before["folds_clustered"]:
            backup = BUILD.parent / "matte-backups" / folder.name
            backup.mkdir(parents=True, exist_ok=True)
            if not (backup / "depth.jpg.orig").exists():
                (backup / "depth.jpg.orig").write_bytes((folder / "depth.jpg").read_bytes())
            cv2.imwrite(str(folder / "depth.jpg"), out_depth, [cv2.IMWRITE_JPEG_QUALITY, 95])
            row["written"] = True
        else:
            row["written"] = False
        out.write(json.dumps(row) + "\n")
        out.flush()
        print(f"{folder.name}: {before['folds_clustered']} -> {clustered} "
              f"({gain*100:.0f}%) {'WRITTEN' if row['written'] else 'kept'}", flush=True)

written = [r for r in rows if r["written"]]
print(f"\ndone: {len(written)} of {len(rows)} written")
for r in sorted(written, key=lambda r: -r["gain"])[:10]:
    print(f"  {r['photo']}: {r['before']} -> {r['after']} ({r['gain']*100:.0f}%)")
