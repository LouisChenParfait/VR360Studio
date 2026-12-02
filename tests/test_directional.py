import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from vr360.calibrate import CalibrationResult
from vr360.media import MediaInfo
from vr360.pipeline import (
    EYE_HEIGHT,
    OUTPUT_WIDTH,
    VideoPlan,
    auxiliary_inputs,
    build_filter,
    ensure_directional_mask,
    prepare_occlusion_mask,
)
from vr360.sync import SyncResult


class DirectionalStereoTests(unittest.TestCase):
    def test_directional_mask_front_rear_and_sides(self):
        path = ensure_directional_mask()
        with Image.open(path) as image:
            self.assertEqual(image.size, (OUTPUT_WIDTH, EYE_HEIGHT))
            self.assertEqual(image.mode, "L")
            pixels = np.asarray(image)
        self.assertEqual(int(pixels[EYE_HEIGHT // 2, OUTPUT_WIDTH // 2]), 255)
        self.assertEqual(int(pixels[EYE_HEIGHT // 2, 0]), 0)
        self.assertEqual(int(pixels[EYE_HEIGHT // 2, -1]), 0)
        self.assertEqual(int(pixels[EYE_HEIGHT // 2, OUTPUT_WIDTH // 4]), 128)
        self.assertEqual(int(pixels[EYE_HEIGHT // 2, OUTPUT_WIDTH * 3 // 4]), 128)

    def test_occlusion_mask_is_normalized_and_aux_order_is_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "mask.png"
            Image.new("RGB", (32, 16), (255, 255, 255)).save(source)
            normalized = prepare_occlusion_mask(source)
            with Image.open(normalized) as image:
                self.assertEqual(image.size, (OUTPUT_WIDTH, EYE_HEIGHT))
                self.assertEqual(image.mode, "L")

            media = MediaInfo("x", 7680, 3840, 10, 30, "30/1", None, None, False)
            sync = SyncResult(0, 0, 0, 10, "test", 1)
            plan = VideoPlan(
                media, media, sync, CalibrationResult(), 0,
                left_occlusion=str(source), right_occlusion=str(source),
            )
            paths = auxiliary_inputs(plan)
            self.assertEqual(paths[:2], [str(normalized), str(normalized)])
            self.assertEqual(paths[2], str(ensure_directional_mask()))
            graph = build_filter(plan)
            self.assertIn("maskedmerge", graph)
            self.assertIn("format=gbrp", graph)
            self.assertTrue(graph.endswith("format=yuv420p[output]"))


if __name__ == "__main__":
    unittest.main()
