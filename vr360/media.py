from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Callable, Optional

import numpy as np

LogFn = Callable[[str], None]


def hidden_process_kwargs() -> dict:
    """Keep console media tools in the background on Windows."""
    if os.name != "nt":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {
        "creationflags": subprocess.CREATE_NO_WINDOW,
        "startupinfo": startupinfo,
    }


@dataclass
class MediaInfo:
    path: str
    width: int
    height: int
    duration: float
    fps: float
    fps_expr: str
    creation_time: Optional[str]
    timecode: Optional[str]
    has_audio: bool

    def to_dict(self) -> dict:
        return asdict(self)


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def find_tool(name: str) -> str:
    env_name = "VR360_FFMPEG" if name == "ffmpeg" else "VR360_FFPROBE"
    configured = os.environ.get(env_name)
    if configured and Path(configured).is_file():
        return str(Path(configured).resolve())
    exe = f"{name}.exe" if os.name == "nt" else name
    local = project_root() / "tools" / "ffmpeg" / exe
    if local.is_file():
        return str(local)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(
        f"找不到 {name}。请保留 tools/ffmpeg 目录，或设置 {env_name} 环境变量。"
    )


def run_json(command: list[str]) -> dict:
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, **hidden_process_kwargs())
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip())
    return json.loads(proc.stdout.decode("utf-8", errors="replace"))


def probe(path: str | Path) -> MediaInfo:
    path = str(Path(path).resolve())
    data = run_json([
        find_tool("ffprobe"), "-v", "error", "-show_format", "-show_streams",
        "-of", "json", path,
    ])
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video:
        raise ValueError(f"没有视频流：{path}")
    audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))
    fps_expr = video.get("avg_frame_rate") or video.get("r_frame_rate") or "30/1"
    try:
        fps = float(Fraction(fps_expr))
    except (ValueError, ZeroDivisionError):
        fps, fps_expr = 30.0, "30/1"
    if fps <= 0:
        fps, fps_expr = 30.0, "30/1"
    vtags = video.get("tags", {})
    ftags = data.get("format", {}).get("tags", {})
    duration = float(video.get("duration") or data.get("format", {}).get("duration") or 0)
    return MediaInfo(
        path=path,
        width=int(video["width"]),
        height=int(video["height"]),
        duration=duration,
        fps=fps,
        fps_expr=fps_expr,
        creation_time=vtags.get("creation_time") or ftags.get("creation_time"),
        timecode=vtags.get("timecode") or ftags.get("timecode"),
        has_audio=audio,
    )


def parse_datetime(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def parse_timecode(value: Optional[str], fps: float) -> Optional[float]:
    if not value or not re.fullmatch(r"\d{1,2}:\d{2}:\d{2}[:;]\d{1,3}", value.strip()):
        return None
    hh, mm, ss, ff = re.split(r"[:;]", value.strip())
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + int(ff) / fps


def extract_audio(path: str | Path, sample_rate: int = 12000, log: Optional[LogFn] = None) -> np.ndarray:
    command = [
        find_tool("ffmpeg"), "-v", "error", "-i", str(path), "-vn", "-ac", "1",
        "-ar", str(sample_rate), "-f", "f32le", "-",
    ]
    if log:
        log(f"提取音频：{Path(path).name}")
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, **hidden_process_kwargs())
    if proc.returncode:
        message = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"音频提取失败：{message}")
    return np.frombuffer(proc.stdout, dtype="<f4").astype(np.float32, copy=False)


def extract_frame(
    path: str | Path,
    seconds: float = 0,
    width: int = 960,
    height: int = 480,
) -> np.ndarray:
    command = [find_tool("ffmpeg"), "-v", "error", "-noautorotate"]
    if seconds > 0:
        command += ["-ss", f"{max(0, seconds):.6f}"]
    command += [
        "-i", str(path), "-frames:v", "1", "-vf", f"scale={width}:{height}:flags=bilinear",
        "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ]
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, **hidden_process_kwargs())
    expected = width * height * 3
    if proc.returncode or len(proc.stdout) != expected:
        message = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"帧提取失败（{Path(path).name} @ {seconds:.3f}s）：{message}")
    return np.frombuffer(proc.stdout, dtype=np.uint8).reshape(height, width, 3).copy()


def run_ffmpeg(
    command: list[str],
    duration: float = 0,
    log: Optional[LogFn] = None,
    progress: Optional[Callable[[float], None]] = None,
    cancel_event=None,
) -> None:
    if log:
        log("编码命令：" + subprocess.list2cmdline(command))
    process = subprocess.Popen(
        command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        universal_newlines=True, encoding="utf-8", errors="replace", bufsize=1,
        **hidden_process_kwargs(),
    )
    recent: list[str] = []
    assert process.stderr is not None
    try:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                process.terminate()
                raise RuntimeError("用户取消了任务。")
            line = process.stderr.readline()
            if not line:
                if process.poll() is not None:
                    break
                continue
            line = line.rstrip()
            if not line:
                continue
            recent.append(line)
            recent = recent[-30:]
            if log and ("frame=" in line or "error" in line.lower() or "failed" in line.lower()):
                log(line)
            if progress and duration > 0:
                match = re.search(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", line)
                if match:
                    h, m, s = match.groups()
                    seconds = int(h) * 3600 + int(m) * 60 + float(s)
                    progress(min(1.0, seconds / duration))
    finally:
        if process.poll() is None:
            process.wait()
    if process.returncode:
        raise RuntimeError("FFmpeg 失败：\n" + "\n".join(recent))
    if progress:
        progress(1.0)
