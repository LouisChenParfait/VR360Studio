import sys
import unittest

from vr360.gui_status import HELP_BY_VARIABLE
from vr360.monitor import (
    ProgressEstimator,
    format_hms,
    parse_nvidia_smi,
    windows_memory_reading,
)


class ResourceParsingTests(unittest.TestCase):
    def test_nvidia_csv_and_invalid_lines(self):
        readings = parse_nvidia_smi(
            "0, NVIDIA GeForce RTX 4090, 8123, 24564, 47\n"
            "not a reading\n"
            "1, NVIDIA RTX A6000, 1024, 49140, N/A\n"
        )
        self.assertEqual(len(readings), 2)
        self.assertEqual(readings[0].index, 0)
        self.assertAlmostEqual(readings[0].used_mib, 8123)
        self.assertAlmostEqual(readings[0].utilization, 47)
        self.assertIsNone(readings[1].utilization)

    @unittest.skipUnless(sys.platform == "win32", "Windows API test")
    def test_real_memory_reading(self):
        reading = windows_memory_reading()
        self.assertIsNotNone(reading)
        self.assertGreater(reading.process_bytes, 0)
        self.assertGreater(reading.system_total_bytes, 0)
        self.assertGreaterEqual(reading.system_used_bytes, 0)
        self.assertLessEqual(reading.system_used_bytes, reading.system_total_bytes)


class ProgressEstimatorTests(unittest.TestCase):
    def test_estimate_requires_real_progress_samples(self):
        estimator = ProgressEstimator()
        self.assertIsNone(estimator.remaining(now=0))
        estimator.update(0.0, now=0)
        estimator.update(0.1, now=2)
        self.assertIsNone(estimator.remaining(now=2))
        estimator.update(0.2, now=5)
        self.assertAlmostEqual(estimator.remaining(now=5), 20.0)
        estimator.update(1.0, now=30)
        self.assertEqual(estimator.remaining(now=30), 0.0)

    def test_regressing_progress_resets_samples(self):
        estimator = ProgressEstimator()
        estimator.update(0.5, now=10)
        estimator.update(0.8, now=20)
        estimator.update(0.1, now=30)
        self.assertEqual(len(estimator.samples), 1)
        self.assertIsNone(estimator.remaining(now=30))

    def test_duration_format_supports_long_jobs(self):
        self.assertEqual(format_hms(None), "—")
        self.assertEqual(format_hms(59), "00:00:59")
        self.assertEqual(format_hms(3661), "01:01:01")
        self.assertEqual(format_hms(20 * 3600 + 2), "20:00:02")


class HelpCoverageTests(unittest.TestCase):
    def test_all_variable_help_has_role_choices_and_recommendation(self):
        required = {
            "sync", "convergence", "encoder", "quality", "preview", "color",
            "align", "flow", "flow_width", "directional", "pair", "each",
        }
        self.assertTrue(required.issubset(HELP_BY_VARIABLE))
        for key, text in HELP_BY_VARIABLE.items():
            with self.subTest(key=key):
                self.assertIn("作用：", text)
                self.assertIn("选项：", text)
                self.assertIn("推荐：", text)
        for choice in ("auto", "timecode", "audio", "onset"):
            self.assertIn(choice, HELP_BY_VARIABLE["sync"])
        for choice in ("NVENC", "QSV", "AMF", "libx265"):
            self.assertIn(choice, HELP_BY_VARIABLE["encoder"])


if __name__ == "__main__":
    unittest.main()
