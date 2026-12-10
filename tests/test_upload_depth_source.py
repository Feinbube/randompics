"""An uploaded photo must use the DAV2 map when there is one, and say so when not.

The 20261208-114227 report ("the upper part moves way faster than the lower part")
came from a photo rendered with the SGBM fallback because no DAV2 map existed and
nothing noticed. These tests pin the two halves of the fix: the lookup, and the
entry in the admin's depth worklist.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import add_photo  # noqa: E402


class Dav2LookupTest(unittest.TestCase):
    def test_the_map_is_found_by_id_with_dashes_normalised(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "dav2_20261208_114227.png").write_bytes(b"x")
            with mock.patch.object(add_photo, "DAV2_DIR", cache):
                self.assertEqual(add_photo.dav2_map("20261208-114227"),
                                 cache / "dav2_20261208_114227.png")
                self.assertIsNone(add_photo.dav2_map("20240101-000000"))

    def test_no_cache_directory_means_no_map(self):
        with mock.patch.object(add_photo, "DAV2_DIR", Path("/nonexistent/dav2")):
            self.assertIsNone(add_photo.dav2_map("20261208-114227"))


class DepthWorklistTest(unittest.TestCase):
    def test_the_photo_is_added_without_dropping_existing_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            issues_file = Path(tmp) / "depth-issues.json"
            issues_file.write_text(json.dumps({"issues": {"20240101-000000": {"note": "alt"}}}))
            with mock.patch.object(add_photo, "DEPTH_ISSUES", issues_file):
                add_photo.mark_depth_fallback("20261208-114227")
            data = json.loads(issues_file.read_text())
            self.assertIn("20240101-000000", data["issues"])
            self.assertIn("20261208-114227", data["issues"])
            self.assertIn("SGBM", data["issues"]["20261208-114227"]["note"])

    def test_a_missing_or_broken_file_is_recreated(self):
        with tempfile.TemporaryDirectory() as tmp:
            issues_file = Path(tmp) / "depth-issues.json"
            issues_file.write_text("{not json")
            with mock.patch.object(add_photo, "DEPTH_ISSUES", issues_file):
                add_photo.mark_depth_fallback("20261208-114227")
            data = json.loads(issues_file.read_text())
            self.assertEqual(list(data["issues"]), ["20261208-114227"])


if __name__ == "__main__":
    unittest.main()
