import tempfile
import unittest
from pathlib import Path

import numpy as np

from vr360.calibrate import phase_correlate
from vr360.pipeline import pair_photos
from vr360.sync import _gcc_phat, _offset_to_trim
from vr360.media import MediaInfo


class SyncTests(unittest.TestCase):
    def test_gcc_phat_offset_and_sign(self):
        rng = np.random.default_rng(42)
        rate = 2000
        event = rng.normal(0, 1, rate * 3).astype(np.float32)
        right = np.zeros(rate * 5, dtype=np.float32)
        left = np.zeros(rate * 5, dtype=np.float32)
        left[rate:rate + len(event)] = event
        start = rate + int(0.375 * rate)
        right[start:start + len(event)] = event
        offset, ratio, confidence, _ = _gcc_phat(left, right, rate, 1.0)
        self.assertAlmostEqual(offset, 0.375, places=3)
        self.assertGreater(ratio, 2)

    def test_trim_uses_earlier_right_stream(self):
        left = MediaInfo("l", 7680, 3840, 65, 30, "30/1", None, None, True)
        right = MediaInfo("r", 7680, 3840, 67, 30, "30/1", None, None, True)
        ls, rs, duration = _offset_to_trim(left, right, 19.1)
        self.assertEqual((ls, rs), (0, 19.1))
        self.assertAlmostEqual(duration, 47.9)


class CalibrationTests(unittest.TestCase):
    def test_phase_correlation_returns_correction_for_moving(self):
        rng = np.random.default_rng(7)
        reference = rng.normal(0, 1, (256, 512)).astype(np.float32)
        moving = np.roll(reference, shift=(5, 7), axis=(0, 1))
        dx, dy, confidence = phase_correlate(reference, moving)
        self.assertAlmostEqual(dx, -7, delta=0.2)
        self.assertAlmostEqual(dy, -5, delta=0.2)
        self.assertGreater(confidence, 0.5)


class PhotoPairTests(unittest.TestCase):
    def test_filename_time_pairing(self):
        with tempfile.TemporaryDirectory() as tmp:
            left, right = Path(tmp) / "L", Path(tmp) / "R"
            left.mkdir(); right.mkdir()
            for folder, prefix, second in ((left, "L", 10), (right, "R", 11)):
                (folder / f"{prefix}_20261110_1437{second:02d}.jpg").write_bytes(b"test")
            pairs = pair_photos(left, right, "time", 2)
            self.assertEqual(len(pairs), 1)
            self.assertAlmostEqual(pairs[0][2], -1)


if __name__ == "__main__":
    unittest.main()
