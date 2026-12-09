"""The matte rim growth: it must follow the object's colour, stop at a different one, and cap itself."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import repair_mattes as rm  # noqa: E402

H, W = 80, 120
OBJECT = np.array([180, 180, 180], np.uint8)     # BGR: light stone
SKY = np.array([200, 120, 40], np.uint8)         # BGR: blue


def scene_with_strip(strip: int = 6) -> np.ndarray:
    """Left half object colour, a `strip` px band of the same colour, then sky."""
    scene = np.zeros((H, W, 3), np.uint8)
    scene[:, : W // 2] = OBJECT
    scene[:, W // 2: W // 2 + strip] = OBJECT    # the rim the depth model dropped
    scene[:, W // 2 + strip:] = SKY
    return scene


def mask_left(strip_excluded: int = 6) -> np.ndarray:
    m = np.zeros((H, W), np.uint8)
    m[:, : W // 2] = 255                          # the strip is NOT in the matte
    return m


class HoleTest(unittest.TestCase):
    def test_enclosed_transparency_becomes_opaque(self):
        mask = np.zeros((H, W), np.uint8)
        mask[20:60, 20:100] = 255
        mask[35:40, 50:56] = 0                      # 30 px hole inside the object
        out, filled = rm.fill_enclosed_holes(mask)
        self.assertEqual(filled, 30)
        self.assertEqual(int((out[35:40, 50:56] < 250).sum()), 0)

    def test_a_bay_that_reaches_the_border_is_not_filled(self):
        mask = np.zeros((H, W), np.uint8)
        mask[20:60, 20:100] = 255
        mask[35:40, 90:100] = 0                     # opens to the right edge
        out, filled = rm.fill_enclosed_holes(mask)
        self.assertEqual(filled, 0)
        self.assertTrue(np.array_equal(out, mask))

    def test_tiny_flecks_below_min_px_are_left(self):
        mask = np.zeros((H, W), np.uint8)
        mask[20:60, 20:100] = 255
        mask[30:32, 40:42] = 0                      # 4 px, under the floor of 8
        out, filled = rm.fill_enclosed_holes(mask, min_px=8)
        self.assertEqual(filled, 0)


class GrowTest(unittest.TestCase):
    def test_grows_into_the_objects_own_rim(self):
        scene = scene_with_strip(6)
        mask = mask_left()
        out, added = rm.grow_one(mask, scene, np.zeros((H, W), bool), 40, 34, 100.0)
        self.assertGreater(added, 0)
        # the band just right of the matte is claimed now ...
        self.assertGreater(int((out[:, W // 2 + 3] >= 128).sum()), 0)
        # ... and the sky beyond it is not
        self.assertEqual(int((out[:, W // 2 + 20] >= 128).sum()), 0)

    def test_does_not_cross_into_a_different_colour(self):
        scene = scene_with_strip(0)                # sky starts at the matte edge
        out, added = rm.grow_one(mask_left(), scene, np.zeros((H, W), bool), 40, 34, 100.0)
        self.assertEqual(added, 0, "no pixel of a foreign colour may be added")
        self.assertTrue(np.array_equal(out, mask_left()))

    def test_refuses_runaway_growth(self):
        # a uniform scene: growth could flood forever, so the cap must refuse it
        scene = np.full((H, W, 3), 120, np.uint8)
        mask = np.zeros((H, W), np.uint8)
        mask[38:42, 58:62] = 255                   # 16 px seed in a big field
        out, added = rm.grow_one(mask, scene, np.zeros((H, W), bool), 40, 34, 4.0)
        self.assertLess(added, 0, "a refusal is reported as a negative count")
        self.assertTrue(np.array_equal(out, mask), "a refused growth must not change the mask")

    def test_other_mattes_are_not_claimed(self):
        scene = scene_with_strip(6)
        claimed = np.zeros((H, W), bool)
        claimed[:, W // 2 + 1: W // 2 + 4] = True  # a neighbour already owns that band
        out, added = rm.grow_one(mask_left(), scene, claimed, 40, 34, 100.0)
        self.assertEqual(int((out[:, W // 2 + 2] >= 128).sum()), 0,
                         "pixels another matte claims must stay with it")

    def test_rim_colour_is_the_matts_own(self):
        scene = scene_with_strip(6)
        colour = rm.rim_colour(scene, mask_left() >= 128)
        self.assertTrue(np.allclose(colour, OBJECT, atol=2))


class IntegrationTest(unittest.TestCase):
    def test_cli_dry_run_reports_and_changes_nothing(self):
        import subprocess, tempfile, cv2
        with tempfile.TemporaryDirectory() as tmp:
            photo = Path(tmp) / "photos" / "20250101-120000"
            photo.mkdir(parents=True)
            scene = scene_with_strip(6)
            cv2.imwrite(str(photo / "scene.jpg"), scene)
            mask = mask_left()
            mask[30:40, 40:50] = 0                  # a hole the tool must report
            cv2.imwrite(str(photo / "mask1.png"), mask)
            before = (photo / "mask1.png").read_bytes()
            r = subprocess.run([sys.executable, str(Path(rm.__file__)), str(photo)],
                               capture_output=True, text=True)
            self.assertIn("filled 100 enclosed px", r.stdout)
            self.assertIn("dry run", r.stdout)
            self.assertEqual(before, (photo / "mask1.png").read_bytes(),
                             "a dry run must not write")


if __name__ == "__main__":
    unittest.main()
