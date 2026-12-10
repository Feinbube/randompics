#!/usr/bin/env python3
"""Deploy the public gallery to /var/www/randompics.de and verify it.

Never rsync `web/` with --delete against the docroot root: photos/ and covers/
are not part of web/ and would be wiped. They are excluded from the root sync
and deployed on their own.

Checks run against the live vhost through 127.0.0.1 (TLS + Host preserved).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish  # noqa: E402

import paths as _paths

REPO = _paths.REPO
BUILD = _paths.BUILD
DOCROOT = Path("/var/www/randompics.de")
HOST = "randompics.de"


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def write_atomic(path: Path, text: str) -> None:
    """Write via a temp file in the same directory, so a reader never sees a half
    written JSON file and an interrupted deploy leaves the previous one intact."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def rsync(src: Path, dst: Path, delete: bool = True, exclude: tuple[str, ...] = ()) -> None:
    cmd = ["rsync", "-a"] + (["--delete"] if delete else []) + [f"--exclude={e}" for e in exclude]
    cmd += [f"{src}/", f"{dst}/"]
    run(cmd)


ASSET_REF = re.compile(r'((?:src|href)=")((?:[\w.-]+)\.(?:js|css))(?:\?v=[^"]*)?(")')


def write_deployed(docroot: Path, rows: list[dict]) -> None:
    """Record what is live: commit, time, photo and album counts.

    Written here, not only in deploy.sh: the admin's own deploys (visibility
    toggles, moves, cover changes) run deploy.py directly, and the web/ rsync
    with --delete used to remove this file.
    """
    try:
        commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                                capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    record = {
        "commit": commit,
        "deployed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "photos": len(rows),
        "albums": len({row.get("album") for row in rows}),
    }
    write_atomic(docroot / "deployed.json", json.dumps(record, indent=2) + "\n")


def depth_fallback_ids(rows: list[dict]) -> list[str]:
    """Published photos whose depth came from the SGBM fallback, not a DAV2 map."""
    return sorted(row["id"] for row in rows if not row.get("depth_source"))


def stamp_assets(docroot: Path) -> None:
    """Rewrite the ?v= stamps in the deployed index.html from the files' content.
    The stamps in web/index.html are bumped by hand, and a forgotten bump leaves
    browsers on a cached (max-age=3600) viewer.js/app.js that no longer matches
    the rest of the deploy. A content hash cannot be forgotten.
    """
    index = docroot / "index.html"
    html = index.read_text()

    def stamp(match: re.Match) -> str:
        asset = docroot / match.group(2)
        if not asset.is_file():
            return match.group(0)
        digest = hashlib.sha1(asset.read_bytes()).hexdigest()[:10]
        return f"{match.group(1)}{match.group(2)}?v={digest}{match.group(3)}"

    stamped = ASSET_REF.sub(stamp, html)
    if stamped != html:
        write_atomic(index, stamped)


def curl(path: str, head: bool = False) -> tuple[int, bytes]:
    cmd = ["curl", "-s", "--resolve", f"{HOST}:443:127.0.0.1",
           "-o", "-" if not head else "/dev/null"]
    if head:
        cmd.append("-w")
        cmd.append("%{http_code}")
    else:
        cmd.append("-w")
        cmd.append("\n%{http_code}")
    cmd.append(f"https://{HOST}{path}")
    out = subprocess.run(cmd, check=True, capture_output=True).stdout
    body, _, code = out.rpartition(b"\n")
    return int(code), body


def main() -> int:
    local = json.loads((BUILD / "manifest.json").read_text())
    allow_empty = os.environ.get("RP_ALLOW_EMPTY") == "1"
    if not local and not allow_empty:
        print("build/manifest.json is empty — run build.py first", file=sys.stderr)
        return 1
    if not (BUILD / "photos").is_dir():
        print("build/photos missing — run build.py first", file=sys.stderr)
        return 1

    selected = publish.filter_rows(local)
    fallback = depth_fallback_ids(selected)
    if fallback:
        # A photo rendered without a DAV2 map gets the SGBM depth, which cannot
        # match a textureless floor: the near foreground then behaves as far and
        # the frame reads as "the top slides, the bottom is nailed down"
        # (20261208-114227). Loud, because the photo still looks plausible.
        print(f"WARN: {len(fallback)} photo(s) published with the SGBM depth fallback "
              f"(no dav2_<id>.png): {', '.join(fallback[:8])}"
              f"{' …' if len(fallback) > 8 else ''}", file=sys.stderr)

    # albums.json and covers.json must never be copied from web/ as-is: web/ holds
    # the unfiltered labels, so a plain sync would publish the private ones for the
    # moment between the copy and the filtered rewrite below.
    rsync(REPO / "web", DOCROOT,
          exclude=("photos", "covers", "albums.json", "covers.json", "deployed.json"))
    stamp_assets(DOCROOT)
    # Never publish labels of private albums: /albums.json is fetched by the gallery.
    try:
        labels = json.loads(_paths.ALBUMS.read_text())
    except (OSError, ValueError):
        print(f"WARN: no album labels at {_paths.ALBUMS}", file=sys.stderr)
        labels = {}
    public_albums = {row["album"] for row in local}
    published = {slug: meta for slug, meta in labels.items() if slug in public_albums}
    write_atomic(DOCROOT / "albums.json",
                 json.dumps(published, indent=2, ensure_ascii=False) + "\n")
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as handle:
        for row in selected:
            handle.write(f"{row['id']}/\n")
        files_from = handle.name
    try:
        subprocess.run(["rsync", "-a", "--delete", f"--files-from={files_from}",
                        f"{BUILD / 'photos'}/", f"{DOCROOT / 'photos'}/"],
                       check=True)
    finally:
        Path(files_from).unlink(missing_ok=True)
    # --files-from does not delete unlisted directories, so stale photos would stay
    # reachable by URL. Prune everything that is not in this deployment.
    selected_ids = {row["id"] for row in selected}
    for entry in (DOCROOT / "photos").iterdir():
        if entry.is_dir() and entry.name not in selected_ids:
            shutil.rmtree(entry)
        elif entry.is_file() and entry.name != "manifest.json":
            entry.unlink(missing_ok=True)
    write_atomic(DOCROOT / "photos" / "manifest.json",
                 json.dumps(selected, indent=1) + "\n")
    if os.environ.get("RP_SKIP_COVERS") == "1":
        # Fail closed: remove all public covers instead of republishing a stale pick.
        with tempfile.TemporaryDirectory() as empty:
            rsync(Path(empty), DOCROOT / "covers")
        write_atomic(DOCROOT / "covers.json", "{}\n")
    else:
        rsync(BUILD / "covers", DOCROOT / "covers")
        cover_map = BUILD / "covers.json"
        if cover_map.exists():
            write_atomic(DOCROOT / "covers.json", cover_map.read_text())
        else:
            write_atomic(DOCROOT / "covers.json", "{}\n")
    run(["chmod", "-R", "a+rX", str(DOCROOT)])

    failures = []
    code, _ = curl("/", head=True)
    if code != 200:
        failures.append(f"index HTTP {code}")

    code, body = curl("/photos/manifest.json")
    served = json.loads(body) if code == 200 else []
    if len(served) != len(selected):
        failures.append(f"served manifest {len(served)} != selected {len(selected)}")

    first = selected[0]["id"] if selected else None
    if first:
        code, _ = curl(f"/photos/{first}/scene.jpg", head=True)
        if code != 200:
            failures.append(f"sample photo HTTP {code}")

    if os.environ.get("RP_SKIP_COVERS") != "1" and selected:
        try:
            cover_map = json.loads((BUILD / "covers.json").read_text())
        except (OSError, ValueError):
            cover_map = {}
        for slug in sorted({row["album"] for row in selected}):
            if not cover_map.get(slug):
                failures.append(f"missing cover for {slug}")
                continue
            code, _ = curl(f"/covers/{slug}.jpg", head=True)
            if code != 200:
                failures.append(f"cover HTTP {code} for {slug}")

    code, body = curl("/robots.txt")
    if code != 200 or b"Disallow: /s/" not in body:
        failures.append("robots.txt missing or does not disallow /s/")

    if failures:
        print("FAIL: " + "; ".join(failures), file=sys.stderr)
        return 1
    write_deployed(DOCROOT, selected)
    print(f"OK: {len(selected)}/{len(local)} photos in {len({p['album'] for p in selected})} albums live")
    return 0


if __name__ == "__main__":
    sys.exit(main())
