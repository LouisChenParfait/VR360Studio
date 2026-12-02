from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np


@dataclass
class FlowField:
    """Dense L-to-R correspondence and a forward/backward reliability map."""

    flow: np.ndarray
    confidence: np.ndarray


class FlowTransition:
    """Direction-dependent intermediate-view synthesis for a 360 stereo pair.

    The signed direction profile is +1 at the front, -1 at the rear and zero at
    both sides. Instead of cross-fading unregistered views, each eye is rendered
    at an interpolated position between the two cameras. At the sides both eyes
    converge to the same midpoint, so no contradictory image pair is blended.
    """

    def __init__(self, flow_width: int = 960) -> None:
        if flow_width < 240:
            raise ValueError("光流宽度不能小于 240 像素。")
        self.flow_width = int(flow_width)

    @staticmethod
    def direction_profile(width: int) -> np.ndarray:
        """Flow mode starts its smooth transition near 60 degrees from front/rear."""
        x = (np.arange(width, dtype=np.float64) + 0.5) / width
        cosine = np.cos((x - 0.5) * 2 * np.pi)
        q = np.clip(np.abs(cosine) / 0.50, 0, 1)
        strength = q * q * (3 - 2 * q)
        return (strength * np.sign(cosine)).astype(np.float32)

    def _estimate(self, left: np.ndarray, right: np.ndarray) -> FlowField:
        height, width = left.shape[:2]
        small_width = min(self.flow_width, width)
        small_height = max(32, round(height * small_width / width))
        size = (small_width, small_height)
        left_small = cv2.resize(left, size, interpolation=cv2.INTER_AREA)
        right_small = cv2.resize(right, size, interpolation=cv2.INTER_AREA)
        left_gray = cv2.cvtColor(left_small, cv2.COLOR_RGB2GRAY)
        right_gray = cv2.cvtColor(right_small, cv2.COLOR_RGB2GRAY)

        forward = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        forward.setFinestScale(0)
        flow_lr = forward.calc(left_gray, right_gray, None)
        backward = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        backward.setFinestScale(0)
        flow_rl = backward.calc(right_gray, left_gray, None)

        yy, xx = np.mgrid[0:small_height, 0:small_width].astype(np.float32)
        sample_x = np.mod(xx + flow_lr[..., 0], small_width).astype(np.float32)
        sample_y = np.clip(yy + flow_lr[..., 1], 0, small_height - 1).astype(np.float32)
        reverse_at_l = cv2.remap(
            flow_rl, sample_x, sample_y, interpolation=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
        consistency = np.linalg.norm(flow_lr + reverse_at_l, axis=2)
        magnitude = np.linalg.norm(flow_lr, axis=2)
        threshold = 1.25 + 0.08 * magnitude
        confidence = np.clip((threshold - consistency) / (0.75 * threshold), 0, 1)

        warped_right = cv2.remap(
            right_gray, sample_x, sample_y, interpolation=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
        photometric_error = cv2.absdiff(left_gray, warped_right).astype(np.float32)
        photometric_confidence = np.clip((40.0 - photometric_error) / 28.0, 0, 1)
        confidence *= photometric_confidence
        confidence = cv2.GaussianBlur(confidence, (0, 0), 1.1)
        return FlowField(flow_lr.astype(np.float32), confidence.astype(np.float32))

    @staticmethod
    def _resize_field(field: FlowField, width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
        small_height, small_width = field.flow.shape[:2]
        flow = cv2.resize(field.flow, (width, height), interpolation=cv2.INTER_LINEAR)
        flow[..., 0] *= width / small_width
        flow[..., 1] *= height / small_height
        confidence = cv2.resize(field.confidence, (width, height), interpolation=cv2.INTER_LINEAR)
        confidence = np.clip(confidence, 0, 1).astype(np.float32)
        return flow, confidence

    @staticmethod
    def _render_eye(
        left: np.ndarray,
        right: np.ndarray,
        flow: np.ndarray,
        confidence: np.ndarray,
        direction: np.ndarray,
        right_eye: bool,
    ) -> np.ndarray:
        height, width = left.shape[:2]
        yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
        signed = np.broadcast_to(direction[np.newaxis, :], (height, width))
        # Front: L=0/R=1. Rear: L=1/R=0. Both sides: 0.5/0.5.
        viewpoint = 0.5 + 0.5 * signed * (1.0 if right_eye else -1.0)
        viewpoint = viewpoint.astype(np.float32)

        fx, fy = flow[..., 0], flow[..., 1]
        left_x = np.mod(xx - viewpoint * fx, width).astype(np.float32)
        left_y = np.clip(yy - viewpoint * fy, 0, height - 1).astype(np.float32)
        right_x = np.mod(xx + (1.0 - viewpoint) * fx, width).astype(np.float32)
        right_y = np.clip(yy + (1.0 - viewpoint) * fy, 0, height - 1).astype(np.float32)
        sampled_left = cv2.remap(left, left_x, left_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        sampled_right = cv2.remap(right, right_x, right_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

        t = viewpoint[..., np.newaxis]
        morphed = sampled_left.astype(np.float32) * (1.0 - t) + sampled_right.astype(np.float32) * t
        # Keep one fixed reference camera throughout each side sector. Switching
        # reference at the exact side would itself create a vertical seam.
        use_right = np.broadcast_to((xx >= width / 2)[..., np.newaxis], left.shape)
        fallback = np.where(use_right, right, left).astype(np.float32)
        # At the exact side, physical stereo baseline is along the viewing ray.
        # Anchor to one clean monoscopic view instead of trusting a dubious 50/50
        # morph; the squared profile keeps the surrounding transition gradual.
        side_anchor = (1.0 - np.abs(signed)) ** 2
        morphed = morphed * (1.0 - side_anchor[..., np.newaxis]) + fallback * side_anchor[..., np.newaxis]
        reliability = np.maximum(confidence, np.abs(signed))[..., np.newaxis]
        result = morphed * reliability + fallback * (1.0 - reliability)
        return np.clip(np.rint(result), 0, 255).astype(np.uint8)

    def render(
        self,
        left: np.ndarray,
        right: np.ndarray,
        direction: Optional[np.ndarray] = None,
        field: Optional[FlowField] = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        if left.shape != right.shape or left.ndim != 3 or left.shape[2] != 3:
            raise ValueError("光流输入必须是相同尺寸的 RGB 图像。")
        if left.dtype != np.uint8 or right.dtype != np.uint8:
            raise ValueError("光流输入必须为 uint8。")
        height, width = left.shape[:2]
        if direction is None:
            direction = self.direction_profile(width)
        direction = np.asarray(direction, dtype=np.float32)
        if direction.shape != (width,):
            raise ValueError("方向剖面宽度必须与输入图像一致。")
        if field is None:
            field = self._estimate(left, right)
        flow, confidence = self._resize_field(field, width, height)
        left_eye = self._render_eye(left, right, flow, confidence, direction, False)
        right_eye = self._render_eye(left, right, flow, confidence, direction, True)
        return left_eye, right_eye
