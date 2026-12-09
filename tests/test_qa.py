"""The acceptance gate: does it see holes and folds, and does it stay quiet on a clean photo?"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import qa  # noqa: E402

H, W = 64, 48


def make_photo(root: Path, depth: np.ndarray, masks: list[np.ndarray]) -> Path:
    d = root / "photos" / "20250101-120000"
    d.mkdir(parents=True)
    cv2.imwrite(str(d / "depth.jpg"), depth, [cv2.IMWRITE_JPEG_QUALITY, 100])
    for i, m in enumerate(masks, 1):
        cv2.imwrite(str(d / f"mask{i}.png"), m)
    (d / "meta.json").write_text(json.dumps({"masks": len(masks), "anchor": 0.0}))
    return d


class GateTest(unittest.TestCase):
    def test_clean_photo_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            depth = np.full((H, W), 128, np.uint8)          # flat: no fold anywhere
            mask = np.zeros((H, W), np.uint8)
            mask[10:40, 10:38] = 255                        # solid, no hole
            folder = make_photo(Path(tmp), depth, [mask])
            r = qa.measure(folder)
            self.assertEqual(r["holes"], 0)
            self.assertEqual(r["folds_clustered"], 0)
            self.assertEqual(r["bare_folds"], 0)

    def test_hole_inside_a_matte_is_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            depth = np.full((H, W), 128, np.uint8)
            mask = np.zeros((H, W), np.uint8)
            mask[10:40, 10:38] = 255
            mask[20:23, 20:23] = 0                          # 9 px hole, enclosed
            folder = make_photo(Path(tmp), depth, [mask])
            r = qa.measure(folder)
            self.assertEqual(r["holes"], 9)
            self.assertEqual(r["worst_hole_mask"], "mask1.png")

    def test_a_depth_step_is_a_clustered_fold(self):
        with tempfile.TemporaryDirectory() as tmp:
            depth = np.full((H, W), 200, np.uint8)
            depth[:, W // 2:] = 40                           # near -> far step
            mask = np.zeros((H, W), np.uint8)                # covers nothing
            folder = make_photo(Path(tmp), depth, [mask])
            r = qa.measure(folder)
            self.assertGreater(r["folds_clustered"], 0)
            self.assertEqual(r["bare_folds"], r["folds_clustered"],
                             "with no matte every fold is bare")

    def test_a_matte_hides_the_fold_it_covers(self):
        with tempfile.TemporaryDirectory() as tmp:
            depth = np.full((H, W), 200, np.uint8)
            depth[:, W // 2:] = 40
            mask = np.full((H, W), 255, np.uint8)            # covers everything
            folder = make_photo(Path(tmp), depth, [mask])
            r = qa.measure(folder)
            self.assertGreater(r["folds_clustered"], 0)
            self.assertEqual(r["bare_folds"], 0,
                             "a fold under a matte cannot show as sky")

    def test_matte_on_a_real_edge_scores_high(self):
        with tempfile.TemporaryDirectory() as tmp:
            depth = np.full((H, W), 128, np.uint8)
            scene = np.zeros((H, W, 3), np.uint8)
            scene[:, : W // 2] = 30           # dark left half
            scene[:, W // 2:] = 220           # bright right half -> one strong edge
            mask = np.zeros((H, W), np.uint8)
            mask[:, W // 2:] = 255            # boundary exactly on that edge
            folder = make_photo(Path(tmp), depth, [mask])
            cv2.imwrite(str(folder / "scene.jpg"), scene)
            r = qa.measure(folder)
            self.assertGreater(r["matte_edges_min"], 1.5)
            self.assertEqual(r["matte_edges_weak"], 0)

    def test_matte_through_flat_colour_scores_weak(self):
        with tempfile.TemporaryDirectory() as tmp:
            depth = np.full((H, W), 128, np.uint8)
            scene = np.full((H, W, 3), 120, np.uint8)
            scene[:, W // 4:] = 220                        # ONE strong edge at W/4
            mask = np.zeros((H, W), np.uint8)
            mask[10:40, W // 2:W // 2 + 14] = 255          # boundary runs through flat colour
            folder = make_photo(Path(tmp), depth, [mask])
            cv2.imwrite(str(folder / "scene.jpg"), scene)
            r = qa.measure(folder)
            self.assertLess(r["matte_edges_min"], 0.5,
                            "a boundary that crosses no edge must score well below the frame mean")
            self.assertEqual(r["matte_edges_weak"], 1)

    def test_exit_code_follows_the_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            depth = np.full((H, W), 200, np.uint8)
            depth[:, W // 2:] = 40
            folder = make_photo(Path(tmp), depth, [np.zeros((H, W), np.uint8)])
            import subprocess
            py = sys.executable
            bad = subprocess.run([py, str(Path(qa.__file__)), str(folder), "--max-bare", "10"])
            self.assertEqual(bad.returncode, 1)
            ok = subprocess.run([py, str(Path(qa.__file__)), str(folder), "--max-bare", "100000"])
            self.assertEqual(ok.returncode, 0)


if __name__ == "__main__":
    unittest.main()
