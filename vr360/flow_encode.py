from __future__ import annotations

import math
from pathlib import Path
import subprocess
import tempfile
from typing import Optional

import numpy as np

from .flow import FlowTransition
from .media import find_tool, hidden_process_kwargs


def _read_exact(stream, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining:
        block = stream.read(remaining)
        if not block:
            break
        chunks.append(block)
        remaining -= len(block)
    return b"".join(chunks)


def _stop(process: Optional[subprocess.Popen]) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def _log_tail(stream) -> str:
    stream.flush()
    stream.seek(0)
    text = stream.read().decode("utf-8", errors="replace")
    return "\n".join(text.strip().splitlines()[-30:])


def encode_flow_video(
    plan,
    output: Path,
    selected_encoder: str,
    encoder_args: list[str],
    duration: float,
    log=None,
    progress=None,
    cancel_event=None,
) -> None:
    """Decode calibrated views, synthesize the directional transition, and encode.

    RGB frames are streamed between processes; no multi-gigabyte intermediate
    video is written. The two FFmpeg stderr streams use temporary files so a
    quiet pipe can never deadlock the raw-frame renderer.
    """
    from .pipeline import EYE_HEIGHT, OUTPUT_HEIGHT, OUTPUT_WIDTH, auxiliary_inputs, build_filter

    ffmpeg = find_tool("ffmpeg")
    frame_bytes = OUTPUT_WIDTH * OUTPUT_HEIGHT * 3
    total_frames = max(1, math.ceil(duration * plan.left.fps - 1e-6))
    renderer_command = [
        ffmpeg, "-hide_banner", "-y",
        "-ss", f"{plan.sync.left_start:.9f}", "-i", plan.left.path,
        "-ss", f"{plan.sync.right_start:.9f}", "-i", plan.right.path,
    ]
    for auxiliary in auxiliary_inputs(plan):
        renderer_command += ["-framerate", plan.left.fps_expr, "-loop", "1", "-i", auxiliary]
    renderer_command += [
        "-filter_complex", build_filter(plan), "-map", "[output]",
        "-t", f"{duration:.9f}", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
    ]

    encoder_command = [
        ffmpeg, "-hide_banner", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s:v", f"{OUTPUT_WIDTH}x{OUTPUT_HEIGHT}", "-framerate", plan.left.fps_expr,
        "-i", "pipe:0",
    ]
    if plan.left.has_audio or plan.right.has_audio:
        audio_is_left = plan.left.has_audio
        audio_path = plan.left.path if audio_is_left else plan.right.path
        audio_start = plan.sync.left_start if audio_is_left else plan.sync.right_start
        encoder_command += ["-ss", f"{audio_start:.9f}", "-i", audio_path]
    encoder_command += ["-map", "0:v:0"]
    if plan.left.has_audio or plan.right.has_audio:
        encoder_command += ["-map", "1:a:0?"]
    encoder_command += ["-t", f"{duration:.9f}"] + encoder_args + [
        "-pix_fmt", "yuv420p", "-tag:v", "hvc1",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
        "-metadata", "title=360 3DVR Top-Bottom",
        "-metadata", "comment=Left eye top; right eye bottom; equirectangular 360x180 per eye; 7680x3840; optical-flow transition",
        "-metadata:s:v:0", "stereo_mode=top_bottom",
        "-metadata:s:v:0", "projection=equirectangular",
        str(output),
    ]

    if log:
        log(f"斜侧光流重投影：分析宽度 {plan.flow_width}，输出逐帧中间视点，无中间视频文件。")
        log("光流模式计算量较大；建议先使用 3 秒预览检查斜侧过渡。")

    renderer = encoder = None
    try:
        with tempfile.TemporaryFile() as renderer_log, tempfile.TemporaryFile() as encoder_log:
            try:
                encoder = subprocess.Popen(
                    encoder_command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                    stderr=encoder_log, bufsize=0, **hidden_process_kwargs(),
                )
                renderer = subprocess.Popen(
                    renderer_command, stdout=subprocess.PIPE, stderr=renderer_log,
                    bufsize=frame_bytes, **hidden_process_kwargs(),
                )
                assert renderer.stdout is not None and encoder.stdin is not None
                morph = FlowTransition(plan.flow_width)
                direction = morph.direction_profile(OUTPUT_WIDTH)
                frame_index = 0
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError("用户取消了任务。")
                    if encoder.poll() is not None:
                        raise RuntimeError("编码器提前退出：" + _log_tail(encoder_log))
                    raw = _read_exact(renderer.stdout, frame_bytes)
                    if not raw:
                        break
                    if len(raw) != frame_bytes:
                        raise RuntimeError("FFmpeg 返回了不完整的 RGB 帧。")
                    frame = np.frombuffer(raw, dtype=np.uint8).reshape(OUTPUT_HEIGHT, OUTPUT_WIDTH, 3)
                    left = frame[:EYE_HEIGHT]
                    right = frame[EYE_HEIGHT:]
                    left_eye, right_eye = morph.render(left, right, direction)
                    shift = int(round(plan.convergence)) % OUTPUT_WIDTH
                    if shift:
                        right_eye = np.roll(right_eye, shift, axis=1)
                    encoder.stdin.write(np.concatenate((left_eye, right_eye), axis=0).tobytes())
                    frame_index += 1
                    if progress:
                        progress(min(0.99, frame_index / total_frames))
                    if log and (frame_index == 1 or frame_index % 30 == 0):
                        log(f"光流重投影：{frame_index}/{total_frames} 帧")

                renderer.stdout.close()
                renderer_status = renderer.wait(timeout=60)
                if renderer_status:
                    raise RuntimeError("光流解码／校准失败：" + _log_tail(renderer_log))
                if frame_index == 0:
                    raise RuntimeError("没有可处理的视频帧。")
                encoder.stdin.close()
                encoder_status = encoder.wait(timeout=180)
                if encoder_status:
                    raise RuntimeError("光流影片编码失败：" + _log_tail(encoder_log))
                if progress:
                    progress(1.0)
                if log:
                    log(f"光流重投影完成：{frame_index} 帧。")
            except OSError as exc:
                # Windows may report a closed encoder pipe as EINVAL instead of EPIPE.
                raise RuntimeError(f"光流编码管道中断（{exc}）：" + _log_tail(encoder_log)) from exc
    finally:
        _stop(renderer)
        _stop(encoder)
