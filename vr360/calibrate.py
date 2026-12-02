from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
from scipy.fft import rfft2, irfft2
from scipy.signal import find_peaks

from .alignment import (
    combine_rotations,
    estimate_orientation,
    rotation_to_angles,
    warp_equirect,
)
from .media import extract_frame


@dataclass
class CalibrationResult:
    yaw: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0
    alignment_confidence: float = 0.0
    alignment_matches: int = 0
    alignment_inliers: int = 0
    vertical_shift: int = 0
    vertical_shift_subpixel: float = 0.0
    horizontal_disparity: float = 0.0
    confidence: float = 0.0
    color_gains: list[float] = field(default_factory=lambda: [1.0, 1.0, 1.0])
    color_offsets: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    samples: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _gray(rgb: np.ndarray) -> np.ndarray:
    return (rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722).astype(np.float32)


def _parabolic3(a: float, b: float, c: float) -> float:
    denominator = a - 2 * b + c
    if abs(denominator) < 1e-15:
        return 0.0
    return float(np.clip(0.5 * (a - c) / denominator, -0.75, 0.75))


def phase_correlate(reference: np.ndarray, moving: np.ndarray) -> tuple[float, float, float]:
    """Return the x/y shift to apply to moving so it aligns with reference."""
    a = _gray(reference) if reference.ndim == 3 else reference.astype(np.float32)
    b = _gray(moving) if moving.ndim == 3 else moving.astype(np.float32)
    h, w = a.shape
    a = a[h // 8:7 * h // 8, w // 8:7 * w // 8]
    b = b[h // 8:7 * h // 8, w // 8:7 * w // 8]
    h, w = a.shape
    window_y = np.hanning(h).astype(np.float32)[:, None]
    a = (a - np.mean(a)) * window_y
    b = (b - np.mean(b)) * window_y
    fa, fb = rfft2(a), rfft2(b)
    cross = fa * np.conj(fb)
    cross /= np.maximum(np.abs(cross), 1e-9)
    corr = irfft2(cross, s=(h, w)).real
    py, px = np.unravel_index(int(np.argmax(corr)), corr.shape)
    py, px = int(py), int(px)
    dx = _parabolic3(corr[py, (px - 1) % w], corr[py, px], corr[py, (px + 1) % w])
    dy = _parabolic3(corr[(py - 1) % h, px], corr[py, px], corr[(py + 1) % h, px])
    shift_x, shift_y = float(px + dx), float(py + dy)
    if shift_x > w / 2:
        shift_x -= w
    if shift_y > h / 2:
        shift_y -= h
    primary = float(corr[py, px])
    peaks, _ = find_peaks(corr.ravel())
    if len(peaks) > 1:
        values = np.sort(corr.ravel()[peaks])
        secondary = float(values[-2]) if values[-1] >= primary else float(values[-1])
    else:
        secondary = 0.0
    confidence = float(np.clip(1 - secondary / max(primary, 1e-12), 0, 1))
    return shift_x, shift_y, confidence


def _color_transform(left: np.ndarray, right: np.ndarray) -> tuple[list[float], list[float]]:
    h, w = left.shape[:2]
    sl = np.s_[h // 5:4 * h // 5, w // 5:4 * w // 5]
    a = left[sl].reshape(-1, 3).astype(np.float32)
    b = right[sl].reshape(-1, 3).astype(np.float32)
    mask_a = np.all((a > 12) & (a < 245), axis=1)
    mask_b = np.all((b > 12) & (b < 245), axis=1)
    if np.count_nonzero(mask_a) > 100:
        a = a[mask_a]
    if np.count_nonzero(mask_b) > 100:
        b = b[mask_b]
    mean_a, mean_b = np.median(a, axis=0), np.median(b, axis=0)
    std_a = np.percentile(a, 75, axis=0) - np.percentile(a, 25, axis=0)
    std_b = np.percentile(b, 75, axis=0) - np.percentile(b, 25, axis=0)
    gains = np.clip(std_a / np.maximum(std_b, 1.0), 0.75, 1.33)
    offsets = np.clip(mean_a - gains * mean_b, -35.0, 35.0)
    return gains.tolist(), offsets.tolist()


def calibrate_image_pairs(
    pairs: list[tuple[np.ndarray, np.ndarray]],
    color_match: bool = False,
    align_level: bool = True,
    log=None,
) -> CalibrationResult:
    if align_level:
        estimates = [estimate_orientation(left, right) for left, right in pairs]
        rotation = combine_rotations(estimates)
    else:
        estimates = []
        rotation = np.eye(3)
    yaw, pitch, roll = rotation_to_angles(rotation)
    if log and align_level:
        log(f"球面姿态校正：yaw={yaw:+.3f}°，pitch={pitch:+.3f}°，roll={roll:+.3f}°")
        if not any(e.inliers >= 10 for e in estimates):
            log("特征不足或未形成稳定旋转，保留原姿态并继续使用平移校准。")
    samples: list[dict] = []
    has_rotation = align_level and not np.allclose(rotation, np.eye(3), atol=1e-12)
    for index, (left, right) in enumerate(pairs):
        aligned_right = warp_equirect(right, rotation) if has_rotation else right
        dx, dy, confidence = phase_correlate(left, aligned_right)
        gains, offsets = _color_transform(left, aligned_right) if color_match else ([1.0] * 3, [0.0] * 3)
        sample = {
            "horizontal_disparity_at_960": dx,
            "vertical_shift_at_960": dy,
            "confidence": confidence,
            "color_gains": gains,
            "color_offsets": offsets,
        }
        if estimates:
            estimate = estimates[index]
            sample["orientation"] = {
                "yaw": estimate.yaw, "pitch": estimate.pitch, "roll": estimate.roll,
                "matches": estimate.matches, "inliers": estimate.inliers,
                "confidence": estimate.confidence,
                "median_error_degrees": estimate.median_error_degrees,
                "diagnostics": estimate.diagnostics,
            }
        samples.append(sample)
    weights = np.array([max(0.01, s["confidence"]) for s in samples])
    dx = np.array([s["horizontal_disparity_at_960"] for s in samples])
    dy = np.array([s["vertical_shift_at_960"] for s in samples])
    full_dx = float(np.average(dx, weights=weights) * 8.0)
    full_dy = float(np.average(dy, weights=weights) * 8.0)
    gains = np.average(np.array([s["color_gains"] for s in samples]), axis=0, weights=weights)
    offsets = np.average(np.array([s["color_offsets"] for s in samples]), axis=0, weights=weights)
    if estimates:
        orientation_weights = np.array([max(0.01, e.confidence) for e in estimates])
        alignment_confidence = float(np.average(orientation_weights, weights=orientation_weights))
        matches = int(sum(e.matches for e in estimates))
        inliers = int(sum(e.inliers for e in estimates))
    else:
        alignment_confidence, matches, inliers = 0.0, 0, 0
    return CalibrationResult(
        yaw=yaw, pitch=pitch, roll=roll,
        alignment_confidence=alignment_confidence,
        alignment_matches=matches, alignment_inliers=inliers,
        vertical_shift=int(round(full_dy)), vertical_shift_subpixel=full_dy,
        horizontal_disparity=full_dx, confidence=float(np.mean(weights)),
        color_gains=gains.tolist(), color_offsets=offsets.tolist(), samples=samples,
    )


def calibrate(
    left_path: str,
    right_path: str,
    left_start: float,
    right_start: float,
    duration: float,
    color_match: bool = False,
    align_level: bool = True,
    sample_count: int = 3,
    log=None,
) -> CalibrationResult:
    pairs: list[tuple[np.ndarray, np.ndarray]] = []
    times: list[float] = []
    fractions = np.linspace(0.2, 0.8, max(1, sample_count))
    usable = max(0.0, duration - 0.2)
    for fraction in fractions:
        relative = 0.1 + float(fraction) * usable
        lt, rt = left_start + relative, right_start + relative
        if log:
            log(f"球面对齐／相位相关采样：共同时间轴 {relative:.3f}s")
        left = extract_frame(left_path, lt)
        right = extract_frame(right_path, rt)
        pairs.append((left, right))
        times.append(relative)
    result = calibrate_image_pairs(pairs, color_match, align_level, log)
    for sample, relative in zip(result.samples, times):
        sample["time"] = relative
    return result
