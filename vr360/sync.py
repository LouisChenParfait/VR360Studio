from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

import numpy as np
from scipy.signal import correlation_lags, find_peaks, spectrogram
from scipy.fft import next_fast_len, rfft, irfft

from .media import MediaInfo, extract_audio, parse_datetime, parse_timecode


@dataclass
class SyncResult:
    offset_seconds: float
    left_start: float
    right_start: float
    duration: float
    method: str
    confidence: float
    peak_ratio: float = 0.0
    residual_frame: float = 0.0
    diagnostics: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _parabolic(values: np.ndarray, index: int) -> float:
    if index <= 0 or index >= len(values) - 1:
        return 0.0
    a, b, c = float(values[index - 1]), float(values[index]), float(values[index + 1])
    denominator = a - 2 * b + c
    if abs(denominator) < 1e-20:
        return 0.0
    return float(np.clip(0.5 * (a - c) / denominator, -1.0, 1.0))


def _peak_quality(correlation: np.ndarray, index: int, sample_rate: int) -> tuple[float, float]:
    primary = float(correlation[index])
    distance = max(1, int(sample_rate * 0.004))
    peaks, _ = find_peaks(correlation, distance=distance)
    peaks = peaks[np.abs(peaks - index) > distance]
    if not len(peaks):
        return primary, float("inf")
    secondary = float(np.max(correlation[peaks]))
    ratio = primary / max(secondary, 1e-12)
    confidence = float(np.clip(1.0 - secondary / max(primary, 1e-12), 0.0, 1.0))
    return ratio, confidence


def _gcc_phat(
    left: np.ndarray,
    right: np.ndarray,
    sample_rate: int,
    max_lag: float,
    center_lag: float = 0.0,
) -> tuple[float, float, float, dict]:
    n = len(left) + len(right) - 1
    nfft = next_fast_len(n)
    left_spectrum = rfft(left, nfft)
    right_spectrum = rfft(right, nfft)
    cross = left_spectrum * np.conj(right_spectrum)
    cross /= np.maximum(np.abs(cross), 1e-12)
    cc = irfft(cross, nfft)
    limit = nfft // 2 - 1
    radius = int(max_lag * sample_rate)
    center_samples = -int(round(center_lag * sample_rate))
    low = max(-limit, center_samples - radius)
    high = min(limit, center_samples + radius)
    lags = np.arange(low, high + 1)
    values = cc[lags % nfft]
    best = int(np.argmax(values))
    lag = lags[best] + _parabolic(values, best)
    ratio, confidence = _peak_quality(values, best, sample_rate)
    # correlate(left, right) positive lag means left is later. The pipeline needs
    # the opposite sign: how much earlier the right recording started.
    offset = -float(lag) / sample_rate
    return offset, ratio, confidence, {
        "gcc_lag_seconds": float(lag) / sample_rate,
        "gcc_peak": float(values[best]),
        "gcc_searched_lag_seconds": [float(low) / sample_rate, float(high) / sample_rate],
    }


def _onset_strength(samples: np.ndarray, sample_rate: int) -> tuple[np.ndarray, float]:
    hop = 256
    _, _, stft = spectrogram(
        samples, fs=sample_rate, window="hann", nperseg=512, noverlap=512 - hop,
        detrend=False, scaling="spectrum", mode="magnitude",
    )
    compressed = np.log1p(20.0 * stft.astype(np.float32))
    flux = np.maximum(np.diff(compressed, axis=1), 0).sum(axis=0)
    flux -= np.median(flux)
    scale = np.percentile(np.abs(flux), 95)
    if scale > 1e-9:
        flux /= scale
    return flux.astype(np.float32), sample_rate / hop


def _onset_sync(
    left: np.ndarray,
    right: np.ndarray,
    sample_rate: int,
    max_lag: float,
    center_lag: float = 0.0,
) -> tuple[float, float, float, dict]:
    left_onset, rate = _onset_strength(left, sample_rate)
    right_onset, _ = _onset_strength(right, sample_rate)
    nfft = next_fast_len(len(left_onset) + len(right_onset) - 1)
    # Normalized correlation of onset envelopes avoids broad DC peaks.
    a = left_onset - np.mean(left_onset)
    b = right_onset - np.mean(right_onset)
    cc = irfft(rfft(a, nfft) * np.conj(rfft(b, nfft)), nfft)
    limit = nfft // 2 - 1
    radius = int(max_lag * rate)
    center_samples = -int(round(center_lag * rate))
    low, high = max(-limit, center_samples - radius), min(limit, center_samples + radius)
    lags = np.arange(low, high + 1)
    values = cc[lags % nfft]
    best = int(np.argmax(values))
    lag = lags[best] + _parabolic(values, best)
    ratio, confidence = _peak_quality(values, best, rate)
    return -float(lag) / rate, ratio, confidence, {
        "onset_lag_seconds": float(lag) / rate,
        "onset_frame_rate": rate,
    }


def _offset_to_trim(left: MediaInfo, right: MediaInfo, offset: float) -> tuple[float, float, float]:
    left_start = max(0.0, -offset)
    right_start = max(0.0, offset)
    duration = max(0.0, min(left.duration - left_start, right.duration - right_start))
    return left_start, right_start, duration


def synchronize(
    left: MediaInfo,
    right: MediaInfo,
    mode: str = "auto",
    sample_rate: int = 12000,
    max_lag: float = 120.0,
    min_peak_ratio: float = 1.25,
    log=None,
) -> SyncResult:
    if not left.has_audio or not right.has_audio:
        if mode in ("audio", "onset"):
            raise ValueError("两个输入都必须包含音轨才能进行音频同步。")
    if mode not in ("auto", "timecode", "audio", "onset"):
        raise ValueError(f"未知同步模式：{mode}")

    tc_left = parse_timecode(left.timecode, left.fps)
    tc_right = parse_timecode(right.timecode, right.fps)
    if tc_left is not None and tc_right is not None and mode in ("auto", "timecode"):
        offset = tc_left - tc_right
        ls, rs, duration = _offset_to_trim(left, right, offset)
        return SyncResult(offset, ls, rs, duration, "timecode", 1.0, diagnostics={
            "left_timecode": left.timecode, "right_timecode": right.timecode,
        })

    creation_left = parse_datetime(left.creation_time)
    creation_right = parse_datetime(right.creation_time)
    prior = None
    if creation_left is not None and creation_right is not None:
        prior = creation_left - creation_right
    if mode == "timecode":
        if prior is None:
            raise ValueError("输入中没有可用的 SMPTE 时间码或创建时间。")
        ls, rs, duration = _offset_to_trim(left, right, prior)
        return SyncResult(prior, ls, rs, duration, "creation_time", 0.5)

    if not left.has_audio or not right.has_audio:
        if prior is None:
            raise ValueError("无音轨且没有可用时间码，无法自动同步。")
        ls, rs, duration = _offset_to_trim(left, right, prior)
        return SyncResult(prior, ls, rs, duration, "creation_time", 0.5)

    left_audio = extract_audio(left.path, sample_rate, log)
    right_audio = extract_audio(right.path, sample_rate, log)
    left_audio = left_audio - float(np.mean(left_audio))
    right_audio = right_audio - float(np.mean(right_audio))
    if len(left_audio) < sample_rate or len(right_audio) < sample_rate:
        raise ValueError("音轨太短，无法可靠同步。")

    # SMPTE timecode above is authoritative. A creation timestamp is not: some
    # cameras write export/modification time, so never trap audio sync inside it.
    # Keep it as a diagnostic and use the full GCC-PHAT range instead.
    search_lag = max_lag
    center_lag = 0.0
    if mode == "onset":
        offset, ratio, confidence, diagnostics = _onset_sync(
            left_audio, right_audio, sample_rate, search_lag, center_lag,
        )
        method = "onset"
    else:
        offset, ratio, confidence, diagnostics = _gcc_phat(
            left_audio, right_audio, sample_rate, search_lag, center_lag,
        )
        method = "gcc_phat"
        if prior is not None and abs(offset - prior) <= 3.0:
            method = "gcc_phat_refined_timecode"
        if ratio < min_peak_ratio:
            if log:
                log(f"GCC-PHAT 主/次峰比 {ratio:.3f} 过低，可能存在纯音周期伪峰；切换 onset。")
            o_offset, o_ratio, o_confidence, o_diag = _onset_sync(
                left_audio, right_audio, sample_rate, search_lag, center_lag,
            )
            diagnostics["onset_candidate"] = {
                "offset_seconds": o_offset, "peak_ratio": o_ratio, "confidence": o_confidence,
            }
            diagnostics.update(o_diag)
            if o_confidence > confidence and o_ratio > ratio:
                diagnostics["gcc_rejected"] = {
                    "offset_seconds": offset, "peak_ratio": ratio, "confidence": confidence,
                }
                offset, ratio, confidence, method = o_offset, o_ratio, o_confidence, "onset_fallback"
            else:
                diagnostics["onset_rejected"] = "Onset fallback was less distinct than GCC-PHAT; kept GCC-PHAT."
                method += "_low_peak_ratio"
                if log:
                    log("onset 峰更弱，保留 GCC-PHAT 结果；报告中保留低置信度标记。")
    if prior is not None:
        diagnostics["creation_time_prior_seconds"] = prior
    ls, rs, duration = _offset_to_trim(left, right, offset)
    if duration <= 0:
        raise ValueError(f"同步后没有重叠内容（offset={offset:.6f}s）。")
    residual = (offset * left.fps) - round(offset * left.fps)
    return SyncResult(offset, ls, rs, duration, method, confidence, ratio, residual, diagnostics)
