"""A share is materialised end to end: token dir, photos, registry entry.

Regression guard for the admin's "share" action, which returned 500 after the
code/data split because share.py referenced a global that did not exist there.
The test runs create_share for real against a throw-away tree (no network, no
production state).
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import share  # noqa: E402


def build_tree(root: Path, album: str, pid: str) -> Path:
    build = root / "build"
    photo = build / "photos" / pid
    photo.mkdir(parents=True)
    for name in ("scene.jpg", "depth.jpg", "meta.json", "mask1.png"):
        (photo / name).write_bytes(b"x")
    (build / "manifest.json").write_text(json.dumps([{"id": pid, "album": album}]))
    (build / "covers").mkdir()
    return build


class CreateShareTest(unittest.TestCase):
    def test_create_writes_the_share_and_registers_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = build_tree(root, "alpha", "20260101-120000")
            web = root / "web"
            web.mkdir()
            (web / "index.html").write_text('<html><script src="app.js?v=1"></script></html>')
            for asset in ("viewer.js", "xr.js", "app.js", "style.css"):
                (web / asset).write_text("//")
            labels = root / "albums.json"
            labels.write_text(json.dumps({"alpha": {"label": "Alpha"}}))
            shares = root / "shares"
            registry = root / "shares.json"

            with mock.patch.object(share, "WEB", web), \
                 mock.patch.object(share, "SHARES", shares), \
                 mock.patch.object(share, "REGISTRY", registry), \
                 mock.patch.object(share, "LABELS", labels), \
                 mock.patch.object(share._paths, "BUILD", build):
                entry = share.create_share([build], ["alpha"], "Alpha", days=7)

            # Production layout: web/ carries no albums.json (labels live in RP_ROOT);
            # copying it was what made every share create fail with FileNotFoundError.
            self.assertFalse((web / "albums.json").exists())
            token_dir = shares / entry["token"]
            self.assertTrue((token_dir / "index.html").is_file())
            self.assertIn("window.RP_ALBUM", (token_dir / "index.html").read_text())
            self.assertEqual(entry["photos"], 1)
            self.assertTrue((token_dir / "photos" / "20260101-120000" / "scene.jpg").is_file())
            self.assertTrue((token_dir / "photos" / "20260101-120000" / "mask1.png").is_file())
            # Album labels of private albums must not leak into the share.
            kept = json.loads((token_dir / "albums.json").read_text())
            self.assertEqual(set(kept), {"alpha"})
            registered = json.loads(registry.read_text())
            self.assertEqual([row["token"] for row in registered["shares"]], [entry["token"]])

    def test_create_fails_loudly_for_an_album_without_photos(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = build_tree(root, "alpha", "20260101-120000")
            with mock.patch.object(share, "SHARES", root / "shares"), \
                 mock.patch.object(share, "REGISTRY", root / "shares.json"), \
                 mock.patch.object(share._paths, "BUILD", build):
                with self.assertRaises(ValueError):
                    share.create_share([build], ["missing"], "Missing", days=7)

    def test_a_failure_halfway_leaves_no_orphan_directory(self):
        """A broken asset must not leave a share dir nobody can revoke."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = build_tree(root, "alpha", "20260101-120000")
            web = root / "web"
            web.mkdir()
            (web / "index.html").write_text('<html><script src="app.js?v=1"></script></html>')
            for asset in ("viewer.js", "xr.js", "app.js", "style.css"):
                (web / asset).write_text("//")
            labels = root / "albums.json"
            labels.write_text(json.dumps({"alpha": {"label": "Alpha"}}))
            shares = root / "shares"
            (web / "style.css").unlink()  # copy2 raises FileNotFoundError mid-way

            with mock.patch.object(share, "WEB", web), \
                 mock.patch.object(share, "SHARES", shares), \
                 mock.patch.object(share, "REGISTRY", root / "shares.json"), \
                 mock.patch.object(share, "LABELS", labels), \
                 mock.patch.object(share._paths, "BUILD", build):
                with self.assertRaises(FileNotFoundError):
                    share.create_share([build], ["alpha"], "Alpha", days=7)

            leftovers = [p for p in shares.iterdir()] if shares.exists() else []
            self.assertEqual(leftovers, [], f"orphan share dirs: {leftovers}")

    def test_album_labels_fail_closed_when_the_public_manifest_is_unreadable(self):
        """If the label filter cannot run, the share keeps only its own album."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = build_tree(root, "alpha", "20260101-120000")
            web = root / "web"
            web.mkdir()
            (web / "index.html").write_text('<html><script src="app.js?v=1"></script></html>')
            for asset in ("viewer.js", "xr.js", "app.js", "style.css"):
                (web / asset).write_text("//")
            labels = root / "albums.json"
            labels.write_text(json.dumps(
                {"alpha": {"label": "Alpha"}, "secret-album": {"label": "Secret"}}))
            shares = root / "shares"
            missing_build = root / "no-such-build"

            with mock.patch.object(share, "WEB", web), \
                 mock.patch.object(share, "SHARES", shares), \
                 mock.patch.object(share, "REGISTRY", root / "shares.json"), \
                 mock.patch.object(share, "LABELS", labels), \
                 mock.patch.object(share._paths, "BUILD", missing_build):
                entry = share.create_share([build], ["alpha"], "Alpha", days=7)

            kept = json.loads((shares / entry["token"] / "albums.json").read_text())
            self.assertEqual(set(kept), {"alpha"})


class RefreshShareTest(unittest.TestCase):
    def test_refresh_copies_the_current_assets_and_keeps_the_photo_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = build_tree(root, "alpha", "20260101-120000")
            web = root / "web"
            web.mkdir()
            (web / "index.html").write_text('<html><script src="app.js?v=old"></script></html>')
            for asset in ("viewer.js", "xr.js", "app.js", "style.css"):
                (web / asset).write_text("old")
            labels = root / "albums.json"
            labels.write_text(json.dumps({"alpha": {"label": "Alpha"}}))
            shares = root / "shares"

            with mock.patch.object(share, "WEB", web), \
                 mock.patch.object(share, "SHARES", shares), \
                 mock.patch.object(share, "REGISTRY", root / "shares.json"), \
                 mock.patch.object(share, "LABELS", labels), \
                 mock.patch.object(share._paths, "BUILD", build):
                entry = share.create_share([build], ["alpha"], "Alpha", days=7)
                token_dir = shares / entry["token"]
                before = sorted(p.name for p in (token_dir / "photos").iterdir())

                (web / "viewer.js").write_text("new-viewer")
                (web / "app.js").write_text("new-app")
                refreshed = share.refresh_share(entry)

            self.assertTrue(refreshed)
            self.assertEqual((token_dir / "viewer.js").read_text(), "new-viewer")
            self.assertEqual((token_dir / "app.js").read_text(), "new-app")
            # Photo set is untouched — a share keeps what it showed when it was made.
            self.assertEqual(sorted(p.name for p in (token_dir / "photos").iterdir()), before)
            # The index points at the copied file's content, not a stale hand bump.
            html = (token_dir / "index.html").read_text()
            self.assertIn("app.js?v=", html)
            self.assertNotIn("?v=old", html)


if __name__ == "__main__":
    unittest.main()
