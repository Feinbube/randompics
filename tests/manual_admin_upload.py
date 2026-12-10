#!/usr/bin/env python3
"""Manual end-to-end test of the admin UI against the real state: pages, upload, delete.

Not part of unittest discovery (the filename does not start with ``test_``): it renders a
real photo and runs the full rescore, so it needs the production state and a couple of
minutes.

    /srv/randompics/.venv/bin/python tests/manual_admin_upload.py

Runs the Flask app through its test client with a forged session (no password needed —
the point is the code path, not the login), uploads a real SBS original into a PRIVATE
album (so nothing is deployed to the live site), verifies the render landed, then deletes
it through the admin route and checks the tree is back to where it started.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CODE / "pipeline"))
sys.path.insert(0, str(CODE / "admin"))
sys.path.insert(0, str(CODE))

import paths  # noqa: E402

import app as admin  # noqa: E402

ALBUM = "forum"
TMP = Path("/tmp/rp-upload-test")
SAMPLE = Path("/srv/randompics/source/Valencia/SV_20240812_093021.jpg")


def manifest_ids(tree: Path) -> set[str]:
    rows = json.loads((tree / "manifest.json").read_text())
    return {row["id"] for row in rows}


def scores_state() -> dict:
    """scores.json without its 'computed' run timestamp (the only thing that moves)."""
    data = json.loads((Path("/srv/randompics/scores.json")).read_text())
    data.pop("computed", None)
    return data


def main() -> int:
    TMP.mkdir(parents=True, exist_ok=True)
    sample = TMP / "upload-test.jpg"
    shutil.copy2(SAMPLE, sample)

    before_private = manifest_ids(paths.BUILD_PRIVATE)
    before_scores = scores_state()

    client = admin.app.test_client()
    with client.session_transaction() as sess:
        sess["auth"] = True
        sess["csrf"] = "test-csrf"

    ok = True
    print("== pages")
    expected = {
        "/admin/": (200,),
        f"/admin/album/{ALBUM}": (200,),
        "/admin/upload": (405,),  # POST-only route; the form lives on the album page
        "/admin/depth": (200,),
    }
    for path, codes in expected.items():
        r = client.get(path)
        print(f"  GET {path:<28} {r.status_code} (expect {codes[0]})")
        if r.status_code not in codes:
            ok = False

    print("== guard: POST without csrf must be rejected")
    with sample.open("rb") as handle:
        r = client.post("/admin/upload", data={"album": ALBUM, "files": (handle, "x.jpg")})
    print(f"  no-csrf upload -> {r.status_code} (expect 400)")
    ok = ok and r.status_code == 400

    print("== guard: non-JPEG must flash an error, not crash")
    txt = TMP / "note.txt"
    txt.write_text("not an image")
    with txt.open("rb") as handle:
        r = client.post("/admin/upload",
                        data={"album": ALBUM, "csrf": "test-csrf",
                              "files": (handle, "note.txt")},
                        follow_redirects=True)
    body = r.get_data(as_text=True)
    print(f"  txt upload -> {r.status_code}, 'Keine JPEG' in page: {'Keine JPEG' in body}")
    ok = ok and r.status_code == 200 and "Keine JPEG" in body

    print("== real upload (private album, so no deploy)")
    with sample.open("rb") as handle:
        r = client.post("/admin/upload",
                        data={"album": ALBUM, "visibility": "private", "csrf": "test-csrf",
                              "files": (handle, "upload-test.jpg")},
                        follow_redirects=True)
    body = r.get_data(as_text=True)
    print(f"  upload -> {r.status_code}")
    for line in body.splitlines():
        if "Upload " in line and "hinzugef" in line:
            print("  flash:", line.strip()[:200])
            break
    new_ids = sorted(manifest_ids(paths.BUILD_PRIVATE) - before_private)
    print(f"  new ids in build-private: {new_ids}")
    if len(new_ids) != 1:
        print("  FAIL: upload did not create exactly one photo")
        return 1
    ok = ok and r.status_code == 200

    pid = new_ids[0]
    photo_dir = paths.BUILD_PRIVATE / "photos" / pid
    source_file = paths.SOURCE / f"SV_{pid[:8]}_{pid[9:]}.jpg"
    checks = {
        "photo dir": photo_dir.is_dir(),
        "scene.jpg": (photo_dir / "scene.jpg").is_file(),
        "depth.jpg": (photo_dir / "depth.jpg").is_file(),
        "meta.json": (photo_dir / "meta.json").is_file(),
        "source copy": source_file.is_file(),
        "override row": f"{pid} {ALBUM}" in (paths.STATE / "album_overrides.txt").read_text(),
    }
    for name, value in checks.items():
        print(f"  {'OK ' if value else 'FAIL'} {name}")
        ok = ok and value

    print("== delete through the admin route")
    r = client.post("/admin/remove", data={"id": pid, "album": ALBUM, "csrf": "test-csrf"},
                    follow_redirects=True)
    print(f"  remove -> {r.status_code}")
    gone = {
        "photo dir gone": not photo_dir.exists(),
        "source gone": not source_file.exists(),
        "override gone": f"{pid} {ALBUM}" not in (paths.STATE / "album_overrides.txt").read_text(),
        "manifest back": manifest_ids(paths.BUILD_PRIVATE) == before_private,
    }
    for name, value in gone.items():
        print(f"  {'OK ' if value else 'FAIL'} {name}")
        ok = ok and value

    print("== rescore to restore the percentiles")
    r = subprocess.run([sys.executable, str(CODE / "pipeline" / "score.py")],
                       capture_output=True, text=True)
    print(f"  score.py rc={r.returncode}")
    same = scores_state() == before_scores
    print(f"  scores identical to before (ignoring the run timestamp): {same}")
    if not same:
        print("  FAIL: the rescore changed values, not just the timestamp")
        ok = False

    print("RESULT:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
