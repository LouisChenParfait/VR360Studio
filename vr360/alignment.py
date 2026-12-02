from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass
class OrientationEstimate:
    rotation: np.ndarray
    yaw: float
    pitch: float
    roll: float
    matches: int = 0
    inliers: int = 0
    confidence: float = 0.0
    median_error_degrees: float = 0.0
    diagnostics: dict = field(default_factory=dict)


def rotation_matrix(yaw: float, pitch: float, roll: float) -> np.ndarray:
    """FFmpeg-compatible yaw/pitch/roll order (ypr), angles in degrees."""
    y, p, r = np.deg2rad([yaw, pitch, roll])
    cy, sy = np.cos(y), np.sin(y)
    cp, sp = np.cos(p), np.sin(p)
    cr, sr = np.cos(r), np.sin(r)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]], dtype=np.float64)
    rz = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]], dtype=np.float64)
    return ry @ rx @ rz


def rotation_to_angles(rotation: np.ndarray) -> tuple[float, float, float]:
    pitch = -np.arcsin(np.clip(rotation[1, 2], -1, 1))
    yaw = np.arctan2(rotation[0, 2], rotation[2, 2])
    roll = np.arctan2(rotation[1, 0], rotation[1, 1])
    return tuple(np.rad2deg([yaw, pitch, roll]).tolist())


def pixels_to_vectors(points: np.ndarray, width: int, height: int) -> np.ndarray:
    points = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    longitude = (points[:, 0] / width - 0.5) * (2 * np.pi)
    latitude = (0.5 - points[:, 1] / height) * np.pi
    cos_lat = np.cos(latitude)
    return np.column_stack([
        cos_lat * np.sin(longitude),
        np.sin(latitude),
        cos_lat * np.cos(longitude),
    ])


def vectors_to_pixels(vectors: np.ndarray, width: int, height: int) -> np.ndarray:
    vectors = np.asarray(vectors, dtype=np.float64).reshape(-1, 3)
    longitude = np.arctan2(vectors[:, 0], vectors[:, 2])
    latitude = np.arcsin(np.clip(vectors[:, 1], -1, 1))
    x = (longitude / (2 * np.pi) + 0.5) * width
    y = (0.5 - latitude / np.pi) * height
    return np.column_stack([x, y])


def _fit_rotation(right_vectors: np.ndarray, left_vectors: np.ndarray) -> np.ndarray:
    u, _, vt = np.linalg.svd(right_vectors.T @ left_vectors)
    rotation = vt.T @ u.T
    if np.linalg.det(rotation) < 0:
        vt[-1] *= -1
        rotation = vt.T @ u.T
    return rotation


def _angular_errors(rotation: np.ndarray, right: np.ndarray, left: np.ndarray) -> np.ndarray:
    aligned = right @ rotation.T
    dots = np.sum(aligned * left, axis=1)
    return np.arccos(np.clip(dots, -1, 1))


def estimate_orientation(
    left: np.ndarray,
    right: np.ndarray,
    max_features: int = 5000,
    iterations: int = 350,
    threshold_degrees: float = 0.8,
) -> OrientationEstimate:
    """Estimate the 3D rotation that aligns the right panorama to the left.

    SIFT supplies candidate correspondences; RANSAC + Kabsch fits a spherical
    rotation while rejecting moving objects and ordinary stereo parallax.
    """
    height, width = left.shape[:2]
    left_gray = cv2.cvtColor(left, cv2.COLOR_RGB2GRAY)
    right_gray = cv2.cvtColor(right, cv2.COLOR_RGB2GRAY)
    sift = cv2.SIFT_create(nfeatures=max_features, contrastThreshold=0.015, edgeThreshold=12)
    kp_left, desc_left = sift.detectAndCompute(left_gray, None)
    kp_right, desc_right = sift.detectAndCompute(right_gray, None)
    identity = np.eye(3)
    if desc_left is None or desc_right is None or len(kp_left) < 8 or len(kp_right) < 8:
        return OrientationEstimate(identity, 0, 0, 0, diagnostics={"reason": "not enough SIFT features"})
    matcher = cv2.BFMatcher(cv2.NORM_L2)
    candidates = matcher.knnMatch(desc_right, desc_left, k=2)
    good = [m for pair in candidates if len(pair) == 2 for m, n in [pair] if m.distance < 0.76 * n.distance]
    if len(good) < 12:
        return OrientationEstimate(identity, 0, 0, 0, matches=len(good), diagnostics={"reason": "not enough ratio-test matches"})
    right_points = np.float64([kp_right[m.queryIdx].pt for m in good])
    left_points = np.float64([kp_left[m.trainIdx].pt for m in good])
    # Avoid the heavily distorted poles and stereo-camera/nadir regions.
    keep = (
        (right_points[:, 1] > height * 0.10) & (right_points[:, 1] < height * 0.82)
        & (left_points[:, 1] > height * 0.10) & (left_points[:, 1] < height * 0.82)
    )
    right_points, left_points = right_points[keep], left_points[keep]
    if len(right_points) < 12:
        return OrientationEstimate(identity, 0, 0, 0, matches=len(right_points), diagnostics={"reason": "not enough equatorial matches"})
    rv = pixels_to_vectors(right_points, width, height)
    lv = pixels_to_vectors(left_points, width, height)
    rng = np.random.default_rng(36065)
    threshold = np.deg2rad(threshold_degrees)
    best_inliers = np.zeros(len(rv), dtype=bool)
    best_rotation = identity
    count = len(rv)
    for _ in range(iterations):
        indices = rng.choice(count, size=min(4, count), replace=False)
        try:
            rotation = _fit_rotation(rv[indices], lv[indices])
        except np.linalg.LinAlgError:
            continue
        errors = _angular_errors(rotation, rv, lv)
        inliers = errors < threshold
        if np.count_nonzero(inliers) > np.count_nonzero(best_inliers):
            best_inliers, best_rotation = inliers, rotation
    if np.count_nonzero(best_inliers) < 10:
        return OrientationEstimate(identity, 0, 0, 0, matches=count, diagnostics={"reason": "no stable spherical rotation"})
    rotation = best_rotation
    for _ in range(4):
        rotation = _fit_rotation(rv[best_inliers], lv[best_inliers])
        errors = _angular_errors(rotation, rv, lv)
        updated = errors < threshold
        if np.count_nonzero(updated) < 10:
            break
        best_inliers = updated
    errors = _angular_errors(rotation, rv, lv)
    inlier_count = int(np.count_nonzero(best_inliers))
    ratio = inlier_count / count
    median_error = float(np.rad2deg(np.median(errors[best_inliers])))
    yaw, pitch, roll = rotation_to_angles(rotation)
    if max(abs(yaw), abs(pitch), abs(roll)) > 20.0:
        return OrientationEstimate(
            np.eye(3), 0, 0, 0, matches=count,
            diagnostics={"reason": "rejected rotation above 20 degrees", "candidate_angles": [yaw, pitch, roll]},
        )
    confidence = float(np.clip(ratio * (1 - median_error / threshold_degrees), 0, 1))
    return OrientationEstimate(
        rotation, yaw, pitch, roll, matches=count, inliers=inlier_count,
        confidence=confidence, median_error_degrees=median_error,
        diagnostics={"inlier_ratio": ratio},
    )


def warp_equirect(image: np.ndarray, rotation: np.ndarray) -> np.ndarray:
    """Rotate an equirectangular image into the reference camera's coordinates."""
    height, width = image.shape[:2]
    x, y = np.meshgrid(
        np.linspace(0, width, width, endpoint=False, dtype=np.float32) + 0.5,
        np.linspace(0, height, height, endpoint=False, dtype=np.float32) + 0.5,
    )
    points = np.column_stack([x.ravel(), y.ravel()])
    output_vectors = pixels_to_vectors(points, width, height)
    input_vectors = output_vectors @ rotation  # inverse of rotation for orthonormal R
    map_pixels = vectors_to_pixels(input_vectors, width, height).reshape(height, width, 2)
    map_x = map_pixels[..., 0].astype(np.float32) - 0.5
    map_y = map_pixels[..., 1].astype(np.float32) - 0.5
    map_x[map_x < 0] += width
    map_x[map_x >= width] -= width
    return cv2.remap(
        image, map_x, map_y, interpolation=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_WRAP,
        borderValue=(0, 0, 0),
    )


def combine_rotations(estimates: list[OrientationEstimate]) -> np.ndarray:
    usable = [e for e in estimates if e.inliers >= 10]
    if not usable:
        return np.eye(3)
    weights = np.array([max(0.01, e.confidence) * e.inliers for e in usable])
    matrices = np.array([e.rotation for e in usable])
    average = np.average(matrices, axis=0, weights=weights)
    u, _, vt = np.linalg.svd(average)
    rotation = u @ vt
    if np.linalg.det(rotation) < 0:
        u[:, -1] *= -1
        rotation = u @ vt
    return rotation
