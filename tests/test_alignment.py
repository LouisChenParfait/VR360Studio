import unittest

import numpy as np

from vr360.alignment import (
    _fit_rotation,
    pixels_to_vectors,
    rotation_matrix,
    rotation_to_angles,
    warp_equirect,
)
from vr360.calibrate import CalibrationResult
from vr360.media import MediaInfo
from vr360.pipeline import VideoPlan, build_filter
from vr360.sync import SyncResult


class AlignmentTests(unittest.TestCase):
    def test_euler_round_trip(self):
        angles = (4.0, -2.0, 1.25)
        recovered = rotation_to_angles(rotation_matrix(*angles))
        np.testing.assert_allclose(recovered, angles, atol=1e-9)

    def test_kabsch_recovers_spherical_rotation(self):
        rng = np.random.default_rng(12)
        points = np.column_stack([rng.uniform(0, 960, 100), rng.uniform(70, 400, 100)])
        right = pixels_to_vectors(points, 960, 480)
        expected = rotation_matrix(3, -1.5, 0.8)
        left = right @ expected.T
        recovered = _fit_rotation(right, left)
        np.testing.assert_allclose(recovered, expected, atol=1e-10)

    def test_warp_inverse_reduces_rotation(self):
        rng = np.random.default_rng(8)
        blocks = rng.integers(0, 255, (12, 24, 3), dtype=np.uint8)
        image = np.repeat(np.repeat(blocks, 10, axis=0), 10, axis=1)
        rotation = rotation_matrix(5, 2, 1)
        moved = warp_equirect(image, rotation)
        restored = warp_equirect(moved, rotation.T)
        error = np.mean(np.abs(restored[20:100, 20:220].astype(float) - image[20:100, 20:220].astype(float)))
        self.assertLess(error, 20)

    def test_filter_contains_level_alignment_before_vertical_correction(self):
        media = MediaInfo("x", 7680, 3840, 10, 30, "30/1", None, None, False)
        sync = SyncResult(0, 0, 0, 10, "test", 1)
        calibration = CalibrationResult(yaw=2, pitch=-1, roll=0.5, vertical_shift=-20)
        graph = build_filter(VideoPlan(media, media, sync, calibration, 0))
        self.assertIn("v360=e:e:yaw=-2.00000000:pitch=-1.00000000:roll=0.50000000", graph)
        self.assertLess(graph.index("v360"), graph.index("pad=7680"))


if __name__ == "__main__":
    unittest.main()
