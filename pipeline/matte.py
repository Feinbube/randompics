#!/usr/bin/env python3
"""Drive the per-object alpha-matte batch on the Windows desktop GPU.

The renderer's object mattes are depth regions; their edges are a synthetic
feather. This ships ``scene.jpg`` + ``mask1..N.png`` of a batch of photos to the
desktop, solves a real alpha per object with ViTMatte there, and pulls the
alphas back into ``mattes/<id>/`` so ``pipeline/build.py --mattes-dir <dir>``
writes them as the object mattes instead of the feather.

Usage:
  python3 pipeline/matte.py status
  python3 pipeline/matte.py sync [--batch 40] [--limit N] [--ids ID[,ID]]

``sync`` covers every photo in build/ + build-private/, is resumable (a photo
whose alpha count matches its mask count is skipped) and safe to re-run after a
dropped connection.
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
ART = Path.home() / "artifacts" / "randompics-mattes"
MATTES = ART / "mattes"
REMOTE = "Frank@192.168.2.107"
KEY = Path.home() / ".ssh" / "frank_desktop_ed25519"
REMOTE_ROOT = "C:/Users/Frank/gaia/matte_jobs"
REMOTE_PY = "D:/AI/ComfyUI/venv/Scripts/python.exe"
REMOTE_WORKER = "C:/Users/Frank/gaia/matte_worker.py"
SSH = ("ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", "-i", str(KEY), REMOTE)
SCP = ("scp", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", "-i", str(KEY))


def photo_dirs() -> dict[str, Path]:
    """Every rendered photo in either tree, keyed by id."""
    index: dict[str, Path] = {}
    for build in BUILDS:
        photos = build / "photos"
        if not photos.is_dir():
            continue
        for entry in photos.iterdir():
            if entry.is_dir() and entry.name not in index:
                index[entry.name] = entry
    return index


def mask_count(folder: Path) -> int:
    return len(list(folder.glob("mask*.png")))


def matte_done(pid: str, count: int) -> bool:
    target = MATTES / pid
    if not target.is_dir():
        return False
    return len(list(target.glob("alpha*.png"))) >= count > 0


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, **kwargs)


def run_retry(cmd: list[str], attempts: int = 4, **kwargs) -> subprocess.CompletedProcess:
    """A dropped ssh/scp connection is transient — a freshly woken desktop has
    answered ping while sshd or the LAN path was not up yet, which killed a
    whole batch on its first 149 MB upload. Retry, and check the exit code.
    """
    last = None
    for attempt in range(1, attempts + 1):
        last = run(cmd, **kwargs)
        if last.returncode == 0:
            return last
        print(f"  retry {attempt}/{attempts - 1} after exit {last.returncode}, 15s", flush=True)
        time.sleep(15)
    last.check_returncode()
    return last


def export_batch(ids: list[str], index: dict[str, Path], stamp: str) -> Path:
    work = Path(tempfile.mkdtemp(prefix=f"rp-mattes-{stamp}-", dir=ART))
    jobs = work / "jobs"
    jobs.mkdir()
    for pid in ids:
        src = index[pid]
        shutil.copyfile(src / "scene.jpg", jobs / f"{pid}__scene.jpg")
        for mask in sorted(src.glob("mask*.png")):
            shutil.copyfile(mask, jobs / f"{pid}__{mask.name}")
    return work


def push(work: Path, stamp: str) -> str:
    archive = work / f"{stamp}.tar"
    with tarfile.open(archive, "w") as tar:
        for path in sorted((work / "jobs").iterdir()):
            tar.add(path, arcname=f"{stamp}-jobs/{path.name}")
    size_mb = archive.stat().st_size / 1e6
    print(f"batch archive {archive.name} {size_mb:.0f} MB", flush=True)
    remote_tar = f"{REMOTE_ROOT}/{stamp}.tar"
    run_retry([*SCP, str(archive), f"{REMOTE}:{remote_tar}"])
    result = run_retry([*SSH, f"tar -xf {remote_tar} -C {REMOTE_ROOT}"], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"remote extract failed: {result.stderr.strip()}")
    return f"{REMOTE_ROOT}/{stamp}-jobs"


def remote_py(args: str) -> subprocess.CompletedProcess:
    return run_retry([*SSH, f'"{REMOTE_PY}" {args}'])


def pull(work: Path, stamp: str, out_dir: str) -> int:
    remote_tar = f"{REMOTE_ROOT}/{stamp}-out.tar"
    result = run_retry([*SSH, f"tar -cf {remote_tar} -C {out_dir} ."], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"remote tar failed: {result.stderr.strip()}")
    local_tar = work / f"{stamp}-out.tar"
    run_retry([*SCP, f"{REMOTE}:{remote_tar}", str(local_tar)])
    extract = work / "out"
    extract.mkdir()
    with tarfile.open(local_tar) as tar:
        tar.extractall(extract)
    made = 0
    for path in extract.glob("*__alpha*.png"):
        pid, _, rest = path.name.partition("__")
        target = MATTES / pid
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target / rest)
        made += 1
    print(f"imported {made} alpha file(s) from {stamp}", flush=True)
    return made


def remote_cleanup(stamp: str) -> None:
    for name in (f"{stamp}-jobs", f"{stamp}-out"):
        subprocess.run([*SSH, f'rmdir /s /q "{REMOTE_ROOT}/{name}"'], capture_output=True)
    for name in (f"{stamp}.tar", f"{stamp}-out.tar"):
        subprocess.run([*SSH, f'del /q "{REMOTE_ROOT}/{name}"'], capture_output=True)


def sync(batch: int, limit: int | None, only_ids: list[str] | None) -> int:
    ART.mkdir(parents=True, exist_ok=True)
    index = photo_dirs()
    todo = []
    for pid, folder in sorted(index.items()):
        count = mask_count(folder)
        if only_ids and pid not in only_ids:
            continue
        if not matte_done(pid, count):
            todo.append(pid)
    print(f"{len(index)} photos, {len(todo)} without alpha mattes", flush=True)
    if limit is not None:
        todo = todo[:limit]
    run_stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    done = 0
    for start in range(0, len(todo), batch):
        chunk = todo[start:start + batch]
        stamp = f"{run_stamp}-b{start // batch:02d}-{chunk[0]}"[:60]
        work = export_batch(chunk, index, stamp)
        try:
            remote_batch = push(work, stamp)
            remote_out = f"{REMOTE_ROOT}/{stamp}-out"
            result = remote_py(f"{REMOTE_WORKER} {remote_batch} {remote_out}")
            if result.returncode != 0:
                raise RuntimeError(f"matte worker failed ({result.returncode})")
            pull(work, stamp, remote_out)
        finally:
            shutil.rmtree(work, ignore_errors=True)
            remote_cleanup(stamp)
        done += len(chunk)
        print(f"progress: {done}/{len(todo)} in this run", flush=True)
    missing = []
    for pid, folder in sorted(index.items()):
        if only_ids and pid not in only_ids:
            continue
        if not matte_done(pid, mask_count(folder)):
            missing.append(pid)
    total = len([p for p in index if not only_ids or p in only_ids])
    print(f"mattes: {total - len(missing)} done, {len(missing)} missing", flush=True)
    for pid in missing[:10]:
        print("  missing:", pid, flush=True)
    return 0 if not missing else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("probe")
    sync_ap = sub.add_parser("sync")
    sync_ap.add_argument("--batch", type=int, default=40)
    sync_ap.add_argument("--limit", type=int, default=None)
    sync_ap.add_argument("--ids", default=None)
    args = ap.parse_args()

    if args.cmd == "probe":
        return remote_py(f"{REMOTE_WORKER} --probe").returncode
    index = photo_dirs()
    if args.cmd == "status":
        have = sum(1 for pid, folder in index.items() if matte_done(pid, mask_count(folder)))
        print(f"{have}/{len(index)} photos have alpha mattes in {MATTES}")
        return 0
    only = [s.strip() for s in args.ids.split(",")] if args.ids else None
    return sync(args.batch, args.limit, only)


if __name__ == "__main__":
    sys.exit(main())