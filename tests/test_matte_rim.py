"""cover_matte_rim: a rim outside every matte joins the matte it touches."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import render  # noqa: E402

H, W = 200, 300


def scene_with_rim() -> tuple[np.ndarray, np.ndarray]:
    """Blue sky, a grey stone body, and a grey rim band above it that the matte misses."""
    scene = np.zeros((H, W, 3), np.uint8)
    scene[...] = (230, 150, 90)                       # BGR: sky
    scene[100:200, 100:260] = (150, 160, 165)         # body (stone)
    scene[80:100, 100:200] = (140, 150, 155)          # rim band above the body
    matte = np.zeros((H, W), np.uint8)
    matte[100:200, 100:260] = 255                     # matte covers the body only
    return scene, matte


class MatteRimTest(unittest.TestCase):
    def test_rim_joins_the_matte_it_touches(self):
        scene, matte = scene_with_rim()
        (out,) = render.cover_matte_rim([matte], scene, [(90, 60, 220, 120)])
        self.assertTrue((out[82:98, 110:190] == 255).all(), "rim must be fully opaque")

    def test_no_leak_into_sky(self):
        scene, matte = scene_with_rim()
        (out,) = render.cover_matte_rim([matte], scene, [(90, 60, 220, 120)])
        self.assertLess(int(out[60:78, 100:200].max()), 40, "sky above the rim stays out")

    def test_untouched_outside_the_box(self):
        scene, matte = scene_with_rim()
        scene[80:100, 220:260] = (140, 150, 155)      # a second rim band outside the box
        (out,) = render.cover_matte_rim([matte], scene, [(90, 60, 210, 120)])
        self.assertTrue((out[80:100, 225:260] == 0).all())
        self.assertTrue((out[100:200, 100:260] == 255).all(), "existing matte unchanged")

    def test_seam_stays_opaque(self):
        scene, matte = scene_with_rim()
        soft = cv2_blur(matte)                        # the old matte ramps at its edge
        (out,) = render.cover_matte_rim([soft], scene, [(90, 60, 220, 120)])
        seam = out[96:104, 120:180]                   # across the old matte edge
        self.assertGreaterEqual(int(seam.min()), 250, "no half-transparent dip on the seam")

    def test_picks_the_touching_matte_and_keeps_others(self):
        scene, matte = scene_with_rim()
        other = np.zeros_like(matte)
        other[0:20, 0:20] = 255
        a, b = render.cover_matte_rim([other, matte], scene, [(90, 60, 220, 120)])
        self.assertTrue((a == other).all())
        self.assertTrue((b[82:98, 110:190] == 255).all())

    def test_noop_without_boxes(self):
        scene, matte = scene_with_rim()
        (out,) = render.cover_matte_rim([matte], scene, None)
        self.assertTrue((out == matte).all())

    def test_resolution_independent(self):
        scene, matte = scene_with_rim()
        small = render.cv2.resize(matte, (W // 2, H // 2), interpolation=render.cv2.INTER_NEAREST)
        (out,) = render.cover_matte_rim([small], scene, [(90, 60, 220, 120)])
        self.assertTrue((out[41:49, 55:95] == 255).all())


def cv2_blur(matte: np.ndarray) -> np.ndarray:
    return render.cv2.GaussianBlur(matte, (0, 0), 1.5)


if __name__ == "__main__":
    unittest.main()
