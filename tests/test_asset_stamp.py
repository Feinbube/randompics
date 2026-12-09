"""The ?v= cache-bust stamp: set by every manifest writer, moves when an asset's bytes do."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import library  # noqa: E402
from stamp import asset_stamp  # noqa: E402


def make_photo(tree: Path, pid: str) -> Path:
    folder = tree / "photos" / pid
    folder.mkdir(parents=True)
    for name in ("scene.jpg", "depth.jpg", "mask1.png", "scene-r.jpg", "sbs-raw.jpg"):
        (folder / name).write_bytes(b"x")
    (folder / "meta.json").write_text(json.dumps({"masks": 1}))
    return folder


class AssetStampTest(unittest.TestCase):
    def test_rebuild_manifest_keeps_the_stamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            folder = make_photo(tree, "20250101-120000")
            rows = library.rebuild_manifest(tree, overrides={})
            self.assertEqual(rows[0]["v"], asset_stamp(folder))
            self.assertTrue(rows[0]["v"])

    def test_stamp_moves_when_any_asset_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_photo(Path(tmp), "20250101-120000")
            before = asset_stamp(folder)
            for name in ("mask1.png", "scene-r.jpg", "sbs-raw.jpg", "depth.jpg", "scene.jpg"):
                (folder / name).write_bytes(b"y")
                after = asset_stamp(folder)
                self.assertNotEqual(before, after, name)
                before = after

    def test_stamp_ignores_an_mtime_change_without_new_bytes(self):
        # the old mtime-based stamp could not tell this apart from a real change
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_photo(Path(tmp), "20250101-120000")
            before = asset_stamp(folder)
            for name in ("mask1.png", "scene-r.jpg", "sbs-raw.jpg"):
                stat = (folder / name).stat()
                os.utime(folder / name, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
            self.assertEqual(before, asset_stamp(folder),
                             "touching a file does not change what the browser downloads")

    def test_stamp_is_stable_across_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_photo(Path(tmp), "20250101-120000")
            self.assertEqual(asset_stamp(folder), asset_stamp(folder))

    def test_a_new_matte_changes_the_stamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_photo(Path(tmp), "20250101-120000")
            before = asset_stamp(folder)
            (folder / "mask2.png").write_bytes(b"z")     # a rebuild with one more object
            self.assertNotEqual(before, asset_stamp(folder))

    def test_build_still_exports_asset_stamp(self):
        import build  # noqa: F401  (heavy import; checks the re-export only)
        self.assertIs(build.asset_stamp, asset_stamp)


if __name__ == "__main__":
    unittest.main()
