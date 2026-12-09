"""Object segmentation: one matte per enclosed depth surface."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import render  # noqa: E402


def synthetic() -> np.ndarray:
    """Far background, one enclosed near block, one block cut by the frame."""
    depth = np.full((480, 640), 20, np.uint8)
    yy, xx = np.mgrid[0:480, 0:640]
    # smooth ramp inside the blocks so the graph segmenter sees a surface
    enclosed = (xx >= 120) & (xx < 320) & (yy >= 120) & (yy < 340)
    depth[enclosed] = (170 + 60 * (1 - (yy[enclosed] - 120) / 220)).astype(np.uint8)
    cropped = (xx >= 430) & (yy >= 40) & (yy < 200)
    depth[cropped] = 200
    return depth


class ObjectMasksTest(unittest.TestCase):
    def test_enclosed_object_becomes_a_matte(self):
        depth = synthetic()
        masks, binaries, bg = render.object_masks(depth)
        self.assertAlmostEqual(bg, 20.0, delta=2.0)
        self.assertGreaterEqual(len(masks), 1)
        self.assertLessEqual(len(masks), render.MAX_OBJECTS)
        self.assertEqual(len(masks), len(binaries))
        union = np.zeros(depth.shape, bool)
        for binary in binaries:
            union |= binary > 0
        # the enclosed block's centre is covered by the matte union
        self.assertTrue(union[230, 220])
        # the cropped block touches the frame border and must not be an object
        self.assertFalse(union[60, 500])
        # feathered mattes stay in [0, 255]
        for mask in masks:
            self.assertEqual(mask.dtype, np.uint8)
            self.assertLessEqual(int(mask.max()), 255)

    def test_flat_scene_still_yields_one_matte(self):
        depth = np.full((240, 320), 30, np.uint8)
        masks, binaries, bg = render.object_masks(depth)
        self.assertEqual(len(masks), 1)
        self.assertAlmostEqual(bg, 30.0, delta=1.0)
        self.assertTrue((binaries[0] > 0).any())


class MatteSourceTest(unittest.TestCase):
    """load_mattes is the hand-off from the desktop GPU batch: all or nothing."""

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp(prefix="rp-mattes-test-"))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, pid, index, value):
        import cv2
        folder = self.tmp / pid
        folder.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(folder / f"alpha{index}.png"), np.full((8, 8), value, np.uint8))

    def test_no_dir_means_feather(self):
        self.assertIsNone(render.load_mattes(None, "pid", 2))
        self.assertIsNone(render.load_mattes(self.tmp, "pid", 2))

    def test_partial_set_is_rejected(self):
        self._write("pid", 1, 200)
        self.assertIsNone(render.load_mattes(self.tmp, "pid", 2))

    def test_complete_set_is_loaded_in_order(self):
        self._write("pid", 1, 10)
        self._write("pid", 2, 250)
        alphas = render.load_mattes(self.tmp, "pid", 2)
        self.assertIsNotNone(alphas)
        self.assertEqual([int(a[0, 0]) for a in alphas], [10, 250])


class EnclosedHoleTest(unittest.TestCase):
    """A wide enclosed hole must be filled; a see-through gap must stay open."""

    def _matte_with_hole(self, hole_r=27):
        matte = np.zeros((400, 500), np.uint8)
        yy, xx = np.mgrid[0:400, 0:500]
        matte[(yy > 80) & (yy < 340) & (xx > 120) & (xx < 420)] = 255
        disc = (yy - 210) ** 2 + (xx - 270) ** 2 < hole_r ** 2
        matte[disc] = 0
        return matte, disc

    def test_wide_concavity_is_filled(self):
        matte, disc = self._matte_with_hole(hole_r=27)   # 54 px across
        depth = np.full(matte.shape, 20, np.uint8)
        depth[disc] = 120                                 # solidly object
        out = render.fill_enclosed_holes(matte.copy(), depth, cut=33.0)
        self.assertTrue((out[disc] == 255).all())

    def test_see_through_gap_stays_open(self):
        matte, disc = self._matte_with_hole(hole_r=27)
        depth = np.full(matte.shape, 20, np.uint8)        # sky behind the gap
        out = render.fill_enclosed_holes(matte.copy(), depth, cut=33.0)
        self.assertTrue((out[disc] == 0).all())

    def test_open_bay_is_not_filled(self):
        # A U-shaped object whose bay is open to the frame edge: the bay is
        # background, not an enclosed hole, and must stay transparent.
        matte = np.zeros((400, 500), np.uint8)
        yy, xx = np.mgrid[0:400, 0:500]
        matte[(yy > 80) & (yy < 340) & (xx > 120) & (xx < 420)] = 255
        bay = (yy > 180) & (yy < 240) & (xx > 260)          # reaches the right border
        matte[bay] = 0
        depth = np.full(matte.shape, 120, np.uint8)
        out = render.fill_enclosed_holes(matte.copy(), depth, cut=33.0)
        self.assertTrue((out[bay] == 0).all())
        self.assertEqual(int(out.sum()), int(matte.sum()))


if __name__ == "__main__":
    unittest.main()
