#!/usr/bin/env python3
"""Drive the LaMa background-plate batch on the Windows desktop GPU.

The layered 2.5D renderer needs one inpainted plate per photo (scene-bg.jpg +
depth-bg.jpg). The server-side Telea pass is the fallback; this script ships the
scene, depth map and full-resolution plate mask of a batch of photos to the
desktop, runs LaMa there and pulls the plates back into ``plates/<id>/`` so
``pipeline/build.py --plates-dir <art>/plates`` rebuilds with them.

Usage:
  python3 pipeline/plates.py status
  python3 pipeline/plates.py sync [--batch 200] [--limit N]

``sync`` exports every photo in build/ + build-private/ that has no plate yet,
pushes it in batches, runs the worker over ssh and pulls the results back. It is
resumable: a photo with both output files present is skipped on every stage.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUILDS = (REPO / "build", REPO / "build-private")
ART = Path.home() / "artifacts" / "randompics-plates"
JOBS = ART / "jobs"
PLATES = ART / "plates"
REMOTE = "Frank@192.168.2.107"
KEY = Path.home() / ".ssh" / "frank_desktop_ed25519"
REMOTE_ROOT = "C:/Users/Frank/gaia/lama_jobs"
REMOTE_PY = "C:/Users/Frank/gaia/lama-venv/Scripts/python.exe"
REMOTE_WORKER = "C:/Users/Frank/gaia/lama_worker.py"
SSH = ("ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", "-i", str(KEY), REMOTE)
SCP = ("scp", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", "-i", str(KEY))


def photo_ids() -> list[str]:
    """Every rendered photo in either tree that has a plate mask."""
    ids = set()
    for build in BUILDS:
        photos = build / "photos"
        if not photos.is_dir():
            continue
        for entry in photos.iterdir():
            if entry.is_dir() and (entry / "plate-mask.png").exists():
                ids.add(entry.name)
    return sorted(ids)


def plate_done(pid: str) -> bool:
    return (PLATES / pid / "scene-bg.jpg").exists() and (PLATES / pid / "depth-bg.jpg").exists()


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, **kwargs)


def export_batch(ids: list[str], stamp: str) -> Path:
    """Stage one batch's inputs in a flat tar-ready directory."""
    work = Path(tempfile.mkdtemp(prefix=f"rp-plates-{stamp}-", dir=ART))
    jobs = work / "jobs"
    jobs.mkdir()
    index = {}
    for build in BUILDS:
        photos = build / "photos"
        if photos.is_dir():
            for entry in photos.iterdir():
                if entry.is_dir() and entry.name not in index:
                    index[entry.name] = entry
    for pid in ids:
        src = index[pid]
        shutil.copyfile(src / "scene.jpg", jobs / f"{pid}__scene.jpg")
        shutil.copyfile(src / "depth.jpg", jobs / f"{pid}__depth.jpg")
        shutil.copyfile(src / "plate-mask.png", jobs / f"{pid}__mask.png")
    return work


def push(work: Path, stamp: str) -> str:
    archive = work / f"{stamp}.tar"
    with tarfile.open(archive, "w") as tar:
        for path in sorted((work / "jobs").iterdir()):
            tar.add(path, arcname=f"{stamp}-jobs/{path.name}")
    size_mb = archive.stat().st_size / 1e6
    print(f"batch archive {archive.name} {size_mb:.0f} MB", flush=True)
    remote_tar = f"{REMOTE_ROOT}/{stamp}.tar"
    run([*SCP, str(archive), f"{REMOTE}:{remote_tar}"], check=True)
    result = run([*SSH, f"tar -xf {remote_tar} -C {REMOTE_ROOT}"], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"remote extract failed: {result.stderr.strip()}")
    return f"{REMOTE_ROOT}/{stamp}-jobs"


def remote_run(batch: str, out: str) -> None:
    result = run([*SSH, f"{REMOTE_PY} {REMOTE_WORKER} {batch} {out}"])
    if result.returncode != 0:
        raise RuntimeError(f"lama worker failed ({result.returncode})")


def pull(work: Path, stamp: str, out_dir: str) -> None:
    remote_zip = f"{REMOTE_ROOT}/{stamp}-out.tar"
    result = run([*SSH, f"tar -cf {remote_zip} -C {out_dir} ."], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"remote tar failed: {result.stderr.strip()}")
    local_tar = work / f"{stamp}-out.tar"
    run([*SCP, f"{REMOTE}:{remote_zip}", str(local_tar)], check=True)
    extract = work / "out"
    extract.mkdir()
    with tarfile.open(local_tar) as tar:
        tar.extractall(extract)
    made = 0
    for path in extract.glob("*__scene-bg.jpg"):
        pid = path.name[: -len("__scene-bg.jpg")]
        depth = extract / f"{pid}__depth-bg.jpg"
        if not depth.exists():
            continue
        target = PLATES / pid
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target / "scene-bg.jpg")
        shutil.copyfile(depth, target / "depth-bg.jpg")
        made += 1
    print(f"imported {made} plate(s) from {stamp}", flush=True)


def cleanup(work: Path, stamp: str) -> None:
    shutil.rmtree(work, ignore_errors=True)


def remote_cleanup(stamp: str) -> None:
    """Drop this batch's job/out dirs and tars on the desktop.

    The stamp is unique per run (a deterministic one would let the worker's
    skip-existing-outputs rule return plates made for an older mask), so these
    paths are ours alone. Best effort: a failed cleanup must not fail the sync.
    """
    for name in (f"{stamp}-jobs", f"{stamp}-out"):
        subprocess.run([*SSH, f"rmdir /s /q \"{REMOTE_ROOT}/{name}\""],
                       capture_output=True)
    for name in (f"{stamp}.tar", f"{stamp}-out.tar"):
        subprocess.run([*SSH, f"del /q \"{REMOTE_ROOT}/{name}\""], capture_output=True)


def sync(batch: int, limit: int | None) -> int:
    ART.mkdir(parents=True, exist_ok=True)
    ids = photo_ids()
    todo = [pid for pid in ids if not plate_done(pid)]
    print(f"{len(ids)} photos with masks, {len(todo)} without a plate", flush=True)
    if limit is not None:
        todo = todo[:limit]
    done = 0
    run_stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    for start in range(0, len(todo), batch):
        chunk = todo[start:start + batch]
        # Unique per run: the worker skips outputs that already exist, so a
        # reused stamp would silently return plates made for an older mask.
        stamp = f"{run_stamp}-b{start // batch:02d}-{chunk[0]}"[:60]
        work = export_batch(chunk, stamp)
        try:
            remote_batch = push(work, stamp)
            remote_out = f"{REMOTE_ROOT}/{stamp}-out"
            remote_run(remote_batch, remote_out)
            pull(work, stamp, remote_out)
        finally:
            cleanup(work, stamp)
            remote_cleanup(stamp)
        done += len(chunk)
        print(f"progress: {done}/{len(todo)} in this run", flush=True)
    missing = [pid for pid in photo_ids() if not plate_done(pid)]
    print(f"plates: {len(photo_ids()) - len(missing)} done, {len(missing)} missing", flush=True)
    for pid in missing[:10]:
        print("  missing:", pid, flush=True)
    return 0 if not missing else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sync_ap = sub.add_parser("sync")
    sync_ap.add_argument("--batch", type=int, default=200)
    sync_ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    if args.cmd == "status":
        ids = photo_ids()
        have = sum(1 for pid in ids if plate_done(pid))
        print(f"{have}/{len(ids)} photos have LaMa plates in {PLATES}")
        return 0
    return sync(args.batch, args.limit)


if __name__ == "__main__":
    sys.exit(main())
