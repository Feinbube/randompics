"""The deploy warning that would have caught 20261208-114227."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import deploy  # noqa: E402


class DepthFallbackTest(unittest.TestCase):
    def test_photos_without_a_dav2_map_are_listed(self):
        rows = [
            {"id": "20240101-120000", "depth_source": "dav2"},
            {"id": "20240101-120001"},                       # rendered with SGBM
            {"id": "20240101-120002", "depth_source": None},  # explicit null
        ]
        self.assertEqual(deploy.depth_fallback_ids(rows),
                         ["20240101-120001", "20240101-120002"])

    def test_a_fully_learned_library_is_silent(self):
        rows = [{"id": "20240101-120000", "depth_source": "dav2"},
                {"id": "20240101-120001", "depth_source": "dav2"}]
        self.assertEqual(deploy.depth_fallback_ids(rows), [])


if __name__ == "__main__":
    unittest.main()
