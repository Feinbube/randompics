"""The depth repair: it must lower the fold count, leave the rest alone, and refuse its own damage."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import repair_depth as rd  # noqa: E402

H, W = 120, 160


def stepped() -> np.ndarray:
    """Near on the left, far on the right: the step DOWN is the fold."""
    d = np.full((H, W), 190, np.uint8)
    d[:, W // 2:] = 60
    return d


class FoldMetricTest(unittest.TestCase):
    def test_flat_depth_has_no_folds(self):
        self.assertEqual(int(rd.fold_mask(np.full((H, W), 128, np.uint8), 0.0).sum()), 0)

    def test_a_step_is_a_fold(self):
        self.assertGreater(int(rd.fold_mask(stepped(), 0.0).sum()), 0)


class RepairTest(unittest.TestCase):
    def test_repair_lowers_the_fold_count(self):
        depth = stepped()
        before = int(rd.fold_mask(depth, 0.0).sum())
        out, log = rd.repair(depth, 0.0, min_px=50, dilate=3, rounds=3,
                             mode="lipschitz", maxstep=4.0)
        after = int(rd.fold_mask(out, 0.0).sum())
        self.assertLess(after, before, "the repair must reduce the folds")
        self.assertTrue(log, "a repair that works must be logged")

    def test_repair_leaves_far_pixels_alone(self):
        depth = stepped()
        out, _ = rd.repair(depth, 0.0, min_px=50, dilate=2, rounds=1,
                           mode="lipschitz", maxstep=4.0)
        col = 5                                   # far from the step at W/2
        self.assertTrue(np.array_equal(out[:, col], depth[:, col]),
                        "pixels outside every repaired cluster must be untouched")

    def test_lipschitz_spreads_the_step_instead_of_rebasing(self):
        depth = np.full((1, 101), 190, np.uint8)
        depth[0, 50:] = 60
        out = rd.lipschitz(depth, np.ones_like(depth, bool), maxstep=4.0)
        # the step becomes a ramp: no pixel moves more than maxstep from its neighbour
        steps = np.abs(np.diff(out[0].astype(np.int16)))
        self.assertLessEqual(int(steps.max()), 4)
        # and the field is not shifted as a whole: both plateaus keep their level
        self.assertEqual(int(out[0, 0]), 190)
        self.assertEqual(int(out[0, -1]), 60)

    def test_a_repair_that_makes_it_worse_is_rejected(self):
        # non-zero everywhere, so a "fill" cannot help; the acceptance rule must
        # keep the original rather than accept a bigger fold count
        depth = stepped()
        out, log = rd.repair(depth, 0.0, min_px=10_000, dilate=3, rounds=2,
                             mode="fill", maxstep=4.0)
        self.assertEqual(int(rd.fold_mask(out, 0.0).sum()), int(rd.fold_mask(depth, 0.0).sum()))
        self.assertEqual(log, [], "nothing may be logged when nothing was accepted")


if __name__ == "__main__":
    unittest.main()
