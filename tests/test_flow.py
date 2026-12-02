import unittest

import numpy as np

from vr360.calibrate import CalibrationResult
from vr360.flow import FlowTransition
from vr360.media import MediaInfo
from vr360.pipeline import VideoPlan, auxiliary_inputs, build_filter
from vr360.sync import SyncResult


class FlowTransitionTests(unittest.TestCase):
    def setUp(self):
        self.left = np.zeros((64, 128, 3), dtype=np.uint8)
        self.right = np.zeros_like(self.left)
        self.left[24:40, 16:32] = 255
        self.right[24:40, 28:44] = 255
        self.flow = FlowTransition(240)

    def test_front_and_rear_preserve_original_stereo(self):
        left, right = self.flow.render(self.left, self.right, np.ones(128, np.float32))
        self.assertTrue(np.array_equal(left, self.left))
        self.assertTrue(np.array_equal(right, self.right))
        left, right = self.flow.render(self.left, self.right, -np.ones(128, np.float32))
        self.assertTrue(np.array_equal(left, self.right))
        self.assertTrue(np.array_equal(right, self.left))

    def test_side_anchor_converges_to_one_clean_object(self):
        left, right = self.flow.render(self.left, self.right, np.zeros(128, np.float32))
        self.assertTrue(np.array_equal(left, right))
        bright = np.where(left.max(axis=(0, 2)) > 100)[0]
        self.assertGreater(len(bright), 0)
        self.assertLessEqual(len(bright), 20, "A translated object must not remain as two separated ghosts")
        self.assertAlmostEqual(float(np.mean(bright)), 23.5, delta=1.0)

    def test_direction_profile_starts_transition_at_sixty_degrees(self):
        profile = self.flow.direction_profile(360)
        self.assertAlmostEqual(float(profile[120]), 1.0, delta=0.02)
        self.assertAlmostEqual(float(profile[105]), 0.55, delta=0.02)
        self.assertAlmostEqual(float(profile[90]), 0.0, delta=0.001)
        self.assertAlmostEqual(float(profile[180]), 1.0, delta=0.001)

    def test_flow_plan_uses_unmixed_pair_and_defers_convergence(self):
        media = MediaInfo("x", 7680, 3840, 10, 30, "30/1", None, None, False)
        sync = SyncResult(0, 0, 0, 10, "test", 1)
        plan = VideoPlan(
            media, media, sync, CalibrationResult(), convergence=12,
            flow_transition=True, flow_width=960,
        )
        self.assertEqual(auxiliary_inputs(plan), [])
        graph = build_filter(plan)
        self.assertNotIn("maskedmerge", graph)
        self.assertNotIn("[rolled]", graph)
        report = plan.to_dict()
        self.assertTrue(report["flow_transition"]["enabled"])
        self.assertEqual(report["flow_transition"]["analysis_width"], 960)


if __name__ == "__main__":
    unittest.main()
