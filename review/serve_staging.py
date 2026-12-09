#!/usr/bin/env python3
"""Serve a review copy of the gallery over REAL photos, without touching the docroot.

Builds a throw-away docroot of symlinks (nothing is copied, nothing is written next to
your photos) and serves it with the standard library. Run it twice to compare two
versions of the web code over the same photos:

    git worktree add /tmp/rp-main origin/main          # the current version
    python3 review/serve_staging.py --web /tmp/rp-main/web  --photos <build/photos> --port 8001
    python3 review/serve_staging.py --web web               --photos <build/photos> --port 8002

Defaults to 127.0.0.1. Pass --host 0.0.0.0 only to open it from a phone on your LAN, and only
on a trusted network: it serves every photo in --photos, including private albums.

--photos is a directory of <photo-id>/ folders (e.g. build/photos). The manifest is taken from
--manifest, else <photos>/../manifest.json, else <photos>/manifest.json. Covers are picked up
from <photos>/../covers and <photos>/../covers.json when present.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import socketserver
import sys
import tempfile
from pathlib import Path


def link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(src.resolve(), dst)


def build_docroot(web: Path, photos: Path, manifest: Path | None, only: set[str] | None) -> Path:
    root = Path(tempfile.mkdtemp(prefix="rp-review-"))
    for entry in web.iterdir():
        if entry.name in ("photos", "covers", "covers.json"):
            continue
        link(entry, root / entry.name)
    manifest_file = manifest
    for candidate in (photos.parent / "manifest.json", photos / "manifest.json"):
        if manifest_file is None and candidate.is_file():
            manifest_file = candidate
    if manifest_file is None:
        raise SystemExit("no manifest.json found: pass --manifest")
    rows = json.loads(manifest_file.read_text())
    if only:
        rows = [row for row in rows if row.get("id") in only]
    (root / "photos").mkdir()
    kept = []
    for row in rows:
        folder = photos / str(row.get("id", ""))
        if folder.is_dir():
            link(folder, root / "photos" / folder.name)
            kept.append(row)
    (root / "photos" / "manifest.json").write_text(json.dumps(kept, indent=1))
    covers = photos.parent / "covers"
    if covers.is_dir():
        link(covers, root / "covers")
    if (photos.parent / "covers.json").is_file():
        link(photos.parent / "covers.json", root / "covers.json")
    else:
        (root / "covers.json").write_text("{}\n")
    return root


class NoCache(http.server.SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        # Review must always show the files on disk, never a cached copy.
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        if os.environ.get("RP_REVIEW_QUIET") != "1":
            super().log_message(fmt, *args)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--web", type=Path, default=Path(__file__).resolve().parent.parent / "web")
    ap.add_argument("--photos", type=Path, required=True)
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--only", help="comma-separated photo ids (default: all in the manifest)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    if not (args.web / "index.html").is_file():
        raise SystemExit(f"{args.web} has no index.html")
    if not args.photos.is_dir():
        raise SystemExit(f"{args.photos} is not a directory")
    only = {p.strip() for p in args.only.split(",") if p.strip()} if args.only else None
    root = build_docroot(args.web, args.photos, args.manifest, only)
    handler = functools.partial(NoCache, directory=str(root))
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer((args.host, args.port), handler) as server:
        print(f"web    : {args.web.resolve()}\nphotos : {args.photos.resolve()}\n"
              f"open   : http://{args.host}:{args.port}/   (Ctrl-C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
