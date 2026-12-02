import unittest

from vr360.preview import format_timecode, overlap_duration


class PreviewTimingTests(unittest.TestCase):
    def test_overlap_uses_both_sync_offsets(self):
        self.assertAlmostEqual(overlap_duration(100.0, 90.0, 2.0, 5.0), 85.0)

    def test_requested_duration_limits_but_does_not_extend_overlap(self):
        self.assertAlmostEqual(overlap_duration(100.0, 100.0, 1.0, 2.0, 10.0), 10.0)
        self.assertAlmostEqual(overlap_duration(20.0, 20.0, 1.0, 2.0, 100.0), 18.0)

    def test_invalid_overlap_is_clamped(self):
        self.assertEqual(overlap_duration(5.0, 5.0, 6.0, 0.0), 0.0)

    def test_timecode_includes_frame_number(self):
        self.assertEqual(format_timecode(0.0, 30.0), "00:00:00:00")
        self.assertEqual(format_timecode(61.5, 30.0), "00:01:01:15")
        self.assertEqual(format_timecode(59.999, 30.0), "00:01:00:00")


if __name__ == "__main__":
    unittest.main()
