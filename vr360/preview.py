from __future__ import annotations

from pathlib import Path
from typing import Optional

import cv2
import numpy as np


def overlap_duration(
    left_duration: float,
    right_duration: float,
    left_start: float = 0.0,
    right_start: float = 0.0,
    requested_duration: Optional[float] = None,
) -> float:
    """Return the safely previewable overlap after applying both sync offsets."""
    duration = min(left_duration - left_start, right_duration - right_start)
    if requested_duration is not None and requested_duration > 0:
        duration = min(duration, requested_duration)
    return max(0.0, duration)


def format_timecode(seconds: float, fps: float = 30.0) -> str:
    seconds = max(0.0, float(seconds))
    fps = max(1.0, float(fps))
    whole = int(seconds)
    frame = int((seconds - whole) * fps + 0.5)
    if frame >= int(round(fps)):
        whole += 1
        frame = 0
    return f"{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d}:{frame:02d}"


class StereoPreview:
    """Small OpenCV-backed random-access reader for two equirectangular videos."""

    def __init__(self) -> None:
        self.left_capture = None
        self.right_capture = None
        self.left_path = ""
        self.right_path = ""
        self.left_start = 0.0
        self.right_start = 0.0
        self.duration = 0.0
        self.position = 0.0
        self.fps = 30.0
        self.left_size = (0, 0)
        self.right_size = (0, 0)

    @property
    def loaded(self) -> bool:
        return self.left_capture is not None and self.right_capture is not None

    @staticmethod
    def _fps(capture) -> float:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        return fps if 0 < fps < 240 else 30.0

    @staticmethod
    def _duration(capture, fps: float) -> float:
        frames = float(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        return max(0.0, frames / fps) if frames > 0 else 0.0

    @staticmethod
    def _size(capture) -> tuple[int, int]:
        return (
            int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        )

    def open(
        self,
        left_path: str | Path,
        right_path: str | Path,
        left_start: float = 0.0,
        right_start: float = 0.0,
        duration: Optional[float] = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        left_path = str(Path(left_path).resolve())
        right_path = str(Path(right_path).resolve())
        if not Path(left_path).is_file() or not Path(right_path).is_file():
            raise FileNotFoundError("请先选择存在的左右眼视频文件。")
        self.close()
        left = cv2.VideoCapture(left_path)
        right = cv2.VideoCapture(right_path)
        if not left.isOpened() or not right.isOpened():
            left.release()
            right.release()
            raise RuntimeError("无法打开左右目预览；请确认视频编码受当前 OpenCV / FFmpeg 支持。")
        left_fps, right_fps = self._fps(left), self._fps(right)
        if abs(left_fps - right_fps) > 0.01:
            left.release()
            right.release()
            raise ValueError(f"左右眼帧率不一致：{left_fps:.3f} / {right_fps:.3f} fps")
        overlap = overlap_duration(
            self._duration(left, left_fps), self._duration(right, right_fps),
            left_start, right_start, duration,
        )
        if overlap <= 0:
            left.release()
            right.release()
            raise ValueError("左右目没有可预览的重叠时间段。")
        self.left_capture, self.right_capture = left, right
        self.left_path, self.right_path = left_path, right_path
        self.fps = left_fps
        self.left_size, self.right_size = self._size(left), self._size(right)
        self.apply_sync(left_start, right_start, overlap, seek=False)
        return self.seek(0.0)

    def apply_sync(
        self,
        left_start: float,
        right_start: float,
        duration: Optional[float] = None,
        seek: bool = True,
    ) -> Optional[tuple[np.ndarray, np.ndarray]]:
        if not self.loaded:
            raise RuntimeError("尚未载入预览。")
        left_duration = self._duration(self.left_capture, self.fps)
        right_duration = self._duration(self.right_capture, self.fps)
        overlap = overlap_duration(left_duration, right_duration, left_start, right_start, duration)
        if overlap <= 0:
            raise ValueError("同步偏移超出了可预览的视频范围。")
        self.left_start = max(0.0, float(left_start))
        self.right_start = max(0.0, float(right_start))
        self.duration = overlap
        if seek:
            return self.seek(min(self.position, self.duration))
        return None

    def seek(self, seconds: float) -> tuple[np.ndarray, np.ndarray]:
        if not self.loaded:
            raise RuntimeError("尚未载入预览。")
        self.position = min(self.duration, max(0.0, float(seconds)))
        self.left_capture.set(cv2.CAP_PROP_POS_MSEC, (self.left_start + self.position) * 1000.0)
        self.right_capture.set(cv2.CAP_PROP_POS_MSEC, (self.right_start + self.position) * 1000.0)
        ok_left, left = self.left_capture.read()
        ok_right, right = self.right_capture.read()
        if not ok_left or not ok_right:
            raise RuntimeError("无法读取当前时间的左右目画面。")
        return left, right

    def read(self, frame_step: int = 1) -> Optional[tuple[np.ndarray, np.ndarray]]:
        if not self.loaded:
            return None
        for _ in range(max(0, int(frame_step) - 1)):
            if not self.left_capture.grab() or not self.right_capture.grab():
                return None
        ok_left, left = self.left_capture.read()
        ok_right, right = self.right_capture.read()
        if not ok_left or not ok_right:
            return None
        left_milliseconds = self.left_capture.get(cv2.CAP_PROP_POS_MSEC)
        if left_milliseconds > 0:
            self.position = min(self.duration, max(0.0, left_milliseconds / 1000.0 - self.left_start))
        else:
            self.position = min(self.duration, self.position + max(1, frame_step) / self.fps)
        return left, right

    def close(self) -> None:
        if self.left_capture is not None:
            self.left_capture.release()
        if self.right_capture is not None:
            self.right_capture.release()
        self.left_capture = None
        self.right_capture = None
        self.position = 0.0
        self.duration = 0.0
