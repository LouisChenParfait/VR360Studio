from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ExifTags

from .calibrate import CalibrationResult, calibrate, calibrate_image_pairs
from .media import MediaInfo, extract_frame, find_tool, hidden_process_kwargs, probe, run_ffmpeg
from .sync import SyncResult, synchronize

OUTPUT_WIDTH = 7680
OUTPUT_HEIGHT = 3840
EYE_HEIGHT = OUTPUT_HEIGHT // 2
PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".insp"}


@dataclass
class VideoPlan:
    left: MediaInfo
    right: MediaInfo
    sync: SyncResult
    calibration: CalibrationResult
    convergence: float
    directional_stereo: bool = True
    left_occlusion: Optional[str] = None
    right_occlusion: Optional[str] = None
    occlusion_feather: float = 16.0
    flow_transition: bool = False
    flow_width: int = 960

    def to_dict(self) -> dict:
        return {
            "left": self.left.to_dict(), "right": self.right.to_dict(),
            "sync": self.sync.to_dict(), "calibration": self.calibration.to_dict(),
            "convergence_pixels": self.convergence,
            "directional_stereo": self.directional_stereo,
            "flow_transition": {
                "enabled": self.flow_transition,
                "analysis_width": self.flow_width,
                "method": "bidirectional DIS flow with intermediate-view synthesis",
            },
            "occlusion": {
                "left_mask": self.left_occlusion, "right_mask": self.right_occlusion,
                "feather_pixels": self.occlusion_feather,
                "method": "registered opposite-camera cross-fill",
            },
            "output": {"width": OUTPUT_WIDTH, "height": OUTPUT_HEIGHT, "layout": "left-top/right-bottom"},
        }


def make_video_plan(
    left_path: str,
    right_path: str,
    sync_mode: str = "auto",
    convergence: str | float = "0",
    color_match: bool = False,
    align_level: bool = True,
    directional_stereo: bool = True,
    left_occlusion: Optional[str] = None,
    right_occlusion: Optional[str] = None,
    occlusion_feather: float = 16.0,
    max_lag: float = 120.0,
    min_peak_ratio: float = 1.25,
    flow_transition: bool = False,
    flow_width: int = 960,
    log=None,
) -> VideoPlan:
    left, right = probe(left_path), probe(right_path)
    if (left.width, left.height) != (right.width, right.height):
        raise ValueError("左右眼幅面不一致；为避免错误拼接，请先统一源幅面。")
    if abs(left.fps - right.fps) > 0.001:
        raise ValueError(f"左右眼帧率不一致：{left.fps:.6f} vs {right.fps:.6f}")
    sync = synchronize(left, right, sync_mode, max_lag=max_lag, min_peak_ratio=min_peak_ratio, log=log)
    if log:
        log(
            f"同步完成：offset={sync.offset_seconds:+.6f}s，方法={sync.method}，"
            f"主/次峰比={sync.peak_ratio:.3f}，重叠={sync.duration:.3f}s"
        )
        log(f"裁剪起点：左眼 {sync.left_start:.6f}s，右眼 {sync.right_start:.6f}s")
    calibration = calibrate(
        left.path, right.path, sync.left_start, sync.right_start, sync.duration,
        color_match=color_match, align_level=align_level, log=log,
    )
    if str(convergence).lower() == "auto":
        convergence_pixels = float(round(calibration.horizontal_disparity))
    else:
        convergence_pixels = float(convergence)
    if log:
        log(
            f"校准完成：yaw={calibration.yaw:+.3f}°，pitch={calibration.pitch:+.3f}°，"
            f"roll={calibration.roll:+.3f}°；垂直残差 {calibration.vertical_shift:+d}px，"
            f"水平视差 {calibration.horizontal_disparity:+.2f}px，"
            f"立体窗位移 {convergence_pixels:+.2f}px"
        )
    for mask in (left_occlusion, right_occlusion):
        if mask and not Path(mask).is_file():
            raise FileNotFoundError(f"遮挡遮罩不存在：{mask}")
    flow_transition = bool(flow_transition and directional_stereo)
    if flow_transition and log:
        log(f"已启用斜侧光流重投影（分析宽度 {flow_width}），正侧面不再直接混合未配准画面。")
    return VideoPlan(
        left, right, sync, calibration, convergence_pixels,
        directional_stereo, left_occlusion, right_occlusion, occlusion_feather,
        flow_transition, int(flow_width),
    )


def _shift_vertical(label: str, shift: int) -> tuple[list[str], str]:
    if not shift:
        return [], label
    height = EYE_HEIGHT + abs(shift)
    pad_y = max(shift, 0)
    crop_y = max(-shift, 0)
    out = f"{label}v"
    return [f"{label}pad={OUTPUT_WIDTH}:{height}:0:{pad_y}:black,crop={OUTPUT_WIDTH}:{EYE_HEIGHT}:0:{crop_y}[{out[1:-1] if out.startswith('[') else out}]"], out


def _roll_horizontal(label: str, shift: int) -> tuple[list[str], str]:
    shift = shift % OUTPUT_WIDTH
    if not shift:
        return [], label
    # Positive values move picture content to the right. Split/hstack performs
    # a true circular roll, which is preferable to black edges for equirect video.
    out = "[rolled]"
    if shift > 0:
        return [
            f"{label}split=2[roll_a][roll_b]",
            f"[roll_a]crop={shift}:{EYE_HEIGHT}:{OUTPUT_WIDTH - shift}:0[roll_end]",
            f"[roll_b]crop={OUTPUT_WIDTH - shift}:{EYE_HEIGHT}:0:0[roll_start]",
            "[roll_end][roll_start]hstack=inputs=2[rolled]",
        ], out
    raise AssertionError("modulo shift is never negative")


def _lut_filter(calibration: CalibrationResult) -> str:
    channels = []
    for name, gain, offset in zip(("r", "g", "b"), calibration.color_gains, calibration.color_offsets):
        channels.append(f"{name}='clip(val*{gain:.8f}{offset:+.5f},0,255)'")
    return "lutrgb=" + ":".join(channels)


def ensure_directional_mask() -> Path:
    """White selects the left camera for the left eye; black selects the right.

    At the rear this naturally reverses for the opposite eye. Near the two side
    directions both eyes converge to the same 50/50 monoscopic blend.
    """
    path = Path(__file__).resolve().parent.parent / "assets" / "directional_stereo_mask.png"
    if path.is_file():
        with Image.open(path) as existing:
            valid = existing.size == (OUTPUT_WIDTH, EYE_HEIGHT) and existing.mode == "L"
    else:
        valid = False
    if not valid:
        path.parent.mkdir(parents=True, exist_ok=True)
        x = (np.arange(OUTPUT_WIDTH, dtype=np.float64) + 0.5) / OUTPUT_WIDTH
        cosine = np.cos((x - 0.5) * 2 * np.pi)
        q = np.clip((np.abs(cosine) - 0.15) / 0.70, 0, 1)
        strength = q * q * (3 - 2 * q)
        weight = 0.5 * (1 + strength * np.sign(cosine))
        row = np.clip(np.rint(weight * 255), 0, 255).astype(np.uint8)
        pixels = np.repeat(row[np.newaxis, :], EYE_HEIGHT, axis=0)
        Image.fromarray(pixels, mode="L").save(path)
    return path


def prepare_occlusion_mask(path: str | Path) -> Path:
    source = Path(path).resolve()
    signature = f"{source}|{source.stat().st_mtime_ns}|{source.stat().st_size}"
    digest = hashlib.sha1(signature.encode("utf-8")).hexdigest()[:16]
    target = Path(__file__).resolve().parent.parent / "assets" / "mask_cache" / f"{source.stem}_{digest}.png"
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(source) as image:
            mask = image.convert("L").resize((OUTPUT_WIDTH, EYE_HEIGHT), Image.Resampling.LANCZOS)
            mask.save(target)
    return target


def auxiliary_inputs(plan: VideoPlan) -> list[str]:
    paths = []
    if plan.left_occlusion:
        paths.append(str(prepare_occlusion_mask(plan.left_occlusion)))
    if plan.right_occlusion:
        paths.append(str(prepare_occlusion_mask(plan.right_occlusion)))
    if plan.directional_stereo and not plan.flow_transition:
        paths.append(str(ensure_directional_mask()))
    return paths


def _right_geometry(calibration: CalibrationResult) -> str:
    chain = ""
    if any(abs(angle) > 0.0001 for angle in (calibration.yaw, calibration.pitch, calibration.roll)):
        chain += (
            f",v360=e:e:yaw={-calibration.yaw:.8f}:pitch={calibration.pitch:.8f}:"
            f"roll={calibration.roll:.8f}:interp=lanczos"
        )
    if calibration.vertical_shift:
        s = calibration.vertical_shift
        chain += f",pad={OUTPUT_WIDTH}:{EYE_HEIGHT + abs(s)}:0:{max(s, 0)}:black,crop={OUTPUT_WIDTH}:{EYE_HEIGHT}:0:{max(-s, 0)}"
    return chain


def build_filter(plan: VideoPlan, fps: bool = True) -> str:
    fps_filter = f",fps=fps={plan.left.fps_expr}" if fps else ""
    base_scale = f"scale={OUTPUT_WIDTH}:{EYE_HEIGHT}:flags=lanczos:out_color_matrix=bt709:out_range=tv"
    calibration = plan.calibration
    filters = [
        f"[0:v]setpts=PTS-STARTPTS,{base_scale},setsar=1{fps_filter},format=gbrp[left_src]",
        f"[1:v]setpts=PTS-STARTPTS,{base_scale},setsar=1{_right_geometry(calibration)}{fps_filter}[right_geometry]",
    ]
    current = "[right_geometry]"
    if any(abs(g - 1) > 1e-6 or abs(o) > 0.01 for g, o in zip(calibration.color_gains, calibration.color_offsets)):
        filters.append(f"{current}{_lut_filter(calibration)},format=gbrp[right_src]")
        current = "[right_src]"
    else:
        filters.append(f"{current}format=gbrp[right_src]")
        current = "[right_src]"

    aux = auxiliary_inputs(plan)
    mask_index = {path: index + 2 for index, path in enumerate(aux)}
    for name, mask_path, right_geometry in (
        ("left", plan.left_occlusion, False),
        ("right", plan.right_occlusion, True),
    ):
        if not mask_path:
            continue
        index = mask_index[str(prepare_occlusion_mask(mask_path))]
        chain = f"[{index}:v]setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=full,setpts=PTS-STARTPTS,format=gbrp"
        if right_geometry:
            chain += _right_geometry(calibration)
        if plan.occlusion_feather > 0:
            chain += f",gblur=sigma={plan.occlusion_feather:.3f}"
        chain += f"{fps_filter}[{name}_mask]"
        filters.append(chain)

    left_clean, right_clean = "[left_src]", "[right_src]"
    if plan.left_occlusion and plan.right_occlusion:
        filters.extend([
            "[left_src]split=2[left_out][left_fill]",
            "[right_src]split=2[right_out][right_fill]",
            "[left_out][right_fill][left_mask]maskedmerge[left_clean]",
            "[right_out][left_fill][right_mask]maskedmerge[right_clean]",
        ])
        left_clean, right_clean = "[left_clean]", "[right_clean]"
    elif plan.left_occlusion:
        filters.append("[left_src][right_src][left_mask]maskedmerge[left_clean]")
        left_clean = "[left_clean]"
    elif plan.right_occlusion:
        filters.append("[right_src][left_src][right_mask]maskedmerge[right_clean]")
        right_clean = "[right_clean]"

    if plan.directional_stereo and not plan.flow_transition:
        direction_path = str(ensure_directional_mask())
        index = mask_index[direction_path]
        filters.extend([
            f"[{index}:v]setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=full,setpts=PTS-STARTPTS,format=gbrp{fps_filter},split=2[direction_l][direction_r]",
            f"{left_clean}split=2[left_for_l][left_for_r]",
            f"{right_clean}split=2[right_for_l][right_for_r]",
            "[right_for_l][left_for_l][direction_l]maskedmerge[left_eye]",
            "[left_for_r][right_for_r][direction_r]maskedmerge[right_eye]",
        ])
        left_eye, right_eye = "[left_eye]", "[right_eye]"
    else:
        left_eye, right_eye = left_clean, right_clean
    if not plan.flow_transition:
        roll, right_eye = _roll_horizontal(right_eye, int(round(plan.convergence)))
        filters.extend(roll)
    filters.append(f"{left_eye}{right_eye}vstack=inputs=2,format=yuv420p[output]")
    return ";".join(filters)


def available_encoders() -> set[str]:
    proc = subprocess.run(
        [find_tool("ffmpeg"), "-hide_banner", "-encoders"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True,
        **hidden_process_kwargs(),
    )
    text = proc.stdout.decode("utf-8", errors="replace")
    names = set()
    for line in text.splitlines():
        match = re.match(r"\s*V\S*\s+(\S+)", line)
        if match:
            names.add(match.group(1))
    return names


def choose_encoder(requested: str = "auto", log=None) -> str:
    candidates = ["hevc_nvenc", "hevc_qsv", "hevc_amf", "libx265"] if requested == "auto" else [requested]
    installed = available_encoders()
    for encoder in candidates:
        if encoder not in installed:
            continue
        if encoder == "libx265":
            return encoder
        command = [
            find_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
            "color=size=64x64:duration=0.05:rate=30", "-frames:v", "1",
            "-c:v", encoder, "-pix_fmt", "nv12", "-f", "null", "-",
        ]
        try:
            proc = subprocess.run(
                command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=25,
                **hidden_process_kwargs(),
            )
        except subprocess.TimeoutExpired:
            proc = None
        if proc is not None and proc.returncode == 0:
            if log:
                log(f"使用编码器：{encoder}")
            return encoder
        if log:
            log(f"编码器 {encoder} 实测不可用，尝试下一项。")
    if requested != "auto":
        raise RuntimeError(f"编码器 {requested} 不可用。")
    raise RuntimeError("没有可用的 HEVC 编码器。")


def encoder_args(encoder: str, quality: int = 18) -> list[str]:
    if encoder == "libx265":
        return ["-c:v", "libx265", "-preset", "fast", "-crf", str(quality), "-x265-params", "level-idc=6.2:high-tier=1"]
    if encoder == "libx264":
        return ["-c:v", "libx264", "-preset", "fast", "-crf", str(quality), "-level:v", "6.2"]
    if encoder == "hevc_nvenc":
        return ["-c:v", "hevc_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(quality + 1), "-b:v", "80M", "-maxrate", "140M", "-bufsize", "280M", "-level:v", "6.2"]
    if encoder == "hevc_qsv":
        return ["-c:v", "hevc_qsv", "-preset", "medium", "-global_quality", str(quality + 2), "-level:v", "6.2"]
    if encoder == "hevc_amf":
        return ["-c:v", "hevc_amf", "-quality", "quality", "-rc", "vbr_latency", "-qmin", str(quality), "-qmax", str(quality + 8), "-level:v", "6.2"]
    return ["-c:v", encoder, "-crf", str(quality)]


def metadata_hint(output: Path) -> str:
    escaped = str(output).replace('"', '`"')
    return (
        "播放器识别提示\n"
        "==============\n"
        "程序已写入普通 MP4 标签，但不同 VR 播放器对 spherical XMP 的支持不同。\n"
        "如播放器没有自动识别为 360° Top-Bottom，可安装 ExifTool 后执行：\n\n"
        f'exiftool -overwrite_original -XMP-GSpherical:Spherical=true '
        f'-XMP-GSpherical:Stitched=true -XMP-GSpherical:ProjectionType=equirectangular '
        f'-XMP-GSpherical:StereoMode=top-bottom -XMP-GSpherical:StitchingSoftware=VR360Studio "{escaped}"\n\n'
        "布局约定：上半=左眼，下半=右眼；每眼 7680×1920，等距柱状 360°×180°。\n"
    )


def save_plan(plan: VideoPlan, output: Path) -> Path:
    report_path = output.with_suffix(output.suffix + ".analysis.json")
    report_path.write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    output.with_suffix(output.suffix + ".metadata.txt").write_text(metadata_hint(output), encoding="utf-8")
    return report_path


def encode_video(
    plan: VideoPlan,
    output: str | Path,
    encoder: str = "auto",
    quality: int = 18,
    preview_seconds: float = 0,
    overwrite: bool = False,
    log=None,
    progress=None,
    cancel_event=None,
) -> Path:
    output = Path(output).resolve()
    if output.exists() and not overwrite:
        raise FileExistsError(f"输出已存在：{output}。使用 --overwrite 或更换文件名。")
    output.parent.mkdir(parents=True, exist_ok=True)
    selected = choose_encoder(encoder, log)
    duration = plan.sync.duration
    if preview_seconds > 0:
        duration = min(duration, preview_seconds)
    if plan.flow_transition:
        from .flow_encode import encode_flow_video

        encode_flow_video(
            plan, output, selected, encoder_args(selected, quality), duration,
            log=log, progress=progress, cancel_event=cancel_event,
        )
    else:
        command = [find_tool("ffmpeg"), "-hide_banner", "-y" if overwrite else "-n"]
        command += ["-ss", f"{plan.sync.left_start:.9f}", "-i", plan.left.path]
        command += ["-ss", f"{plan.sync.right_start:.9f}", "-i", plan.right.path]
        for auxiliary in auxiliary_inputs(plan):
            command += ["-framerate", plan.left.fps_expr, "-loop", "1", "-i", auxiliary]
        command += ["-filter_complex", build_filter(plan), "-map", "[output]"]
        audio_input = 0 if plan.left.has_audio else 1
        if plan.left.has_audio or plan.right.has_audio:
            command += ["-map", f"{audio_input}:a:0?"]
        command += ["-t", f"{duration:.9f}"]
        command += encoder_args(selected, quality)
        command += [
            "-pix_fmt", "yuv420p", "-tag:v", "hvc1",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
            "-metadata", "title=360 3DVR Top-Bottom",
            "-metadata", "comment=Left eye top; right eye bottom; equirectangular 360x180 per eye; 7680x3840",
            "-metadata:s:v:0", "stereo_mode=top_bottom",
            "-metadata:s:v:0", "projection=equirectangular",
            str(output),
        ]
        run_ffmpeg(command, duration, log, progress, cancel_event)
    save_plan(plan, output)
    if log:
        log(f"输出完成：{output}")
        log("已同时生成同步/校准报告和 spherical XMP 注入提示。")
    return output


def _photo_time(path: Path) -> float:
    try:
        with Image.open(path) as image:
            exif = image.getexif()
            for key, value in exif.items():
                if ExifTags.TAGS.get(key) == "DateTimeOriginal":
                    return datetime.strptime(str(value), "%Y:%m:%d %H:%M:%S").timestamp()
    except Exception:
        pass
    match = re.search(r"(20\d{6})[_-]?(\d{6})", path.stem)
    if match:
        try:
            return datetime.strptime("".join(match.groups()), "%Y%m%d%H%M%S").timestamp()
        except ValueError:
            pass
    return path.stat().st_mtime


def _photo_files(directory: str | Path) -> list[Path]:
    directory = Path(directory)
    if not directory.is_dir():
        raise FileNotFoundError(f"照片目录不存在：{directory}")
    return sorted((p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in PHOTO_EXTENSIONS), key=lambda p: p.name.lower())


def pair_photos(left_dir: str | Path, right_dir: str | Path, method: str = "time", max_gap: float = 5.0) -> list[tuple[Path, Path, float]]:
    left, right = _photo_files(left_dir), _photo_files(right_dir)
    if not left or not right:
        raise ValueError("左右照片目录都必须包含受支持的照片。")
    pairs: list[tuple[Path, Path, float]] = []
    if method == "name":
        right_map = {p.stem.casefold(): p for p in right}
        for l in left:
            r = right_map.get(l.stem.casefold())
            if r:
                pairs.append((l, r, 0.0))
    elif method == "order":
        pairs = [(l, r, 0.0) for l, r in zip(left, right)]
    elif method == "time":
        lt = [(_photo_time(p), p) for p in left]
        rt = [(_photo_time(p), p) for p in right]
        lt.sort(key=lambda item: item[0])
        rt.sort(key=lambda item: item[0])
        i = j = 0
        while i < len(lt) and j < len(rt):
            delta = lt[i][0] - rt[j][0]
            if abs(delta) <= max_gap:
                pairs.append((lt[i][1], rt[j][1], delta))
                i += 1
                j += 1
            elif delta < 0:
                i += 1
            else:
                j += 1
    else:
        raise ValueError(f"未知照片配对方式：{method}")
    if not pairs:
        raise ValueError("没有可配对的照片；请尝试 --pair-by order 或增大 --max-photo-gap。")
    return pairs


def _photo_plan(
    left: Path, right: Path, calibration: Optional[CalibrationResult], convergence: float,
    color_match: bool, align_level: bool, directional_stereo: bool,
    left_occlusion: Optional[str], right_occlusion: Optional[str], occlusion_feather: float,
) -> VideoPlan:
    li, ri = probe(left), probe(right)
    if calibration is None:
        a, b = extract_frame(left), extract_frame(right)
        calibration = calibrate_image_pairs([(a, b)], color_match, align_level)
    sync = SyncResult(0, 0, 0, 0, "photo_pair", 1.0)
    convergence = calibration.horizontal_disparity if math.isclose(convergence, float("inf")) else convergence
    return VideoPlan(
        li, ri, sync, calibration, convergence, directional_stereo,
        left_occlusion, right_occlusion, occlusion_feather,
    )


def batch_photos(
    left_dir: str | Path,
    right_dir: str | Path,
    output_dir: str | Path,
    pair_by: str = "time",
    max_photo_gap: float = 5.0,
    convergence: str | float = "0",
    color_match: bool = False,
    align_level: bool = True,
    directional_stereo: bool = True,
    left_occlusion: Optional[str] = None,
    right_occlusion: Optional[str] = None,
    occlusion_feather: float = 16.0,
    calibrate_each: bool = False,
    overwrite: bool = False,
    log=None,
    progress=None,
) -> list[Path]:
    pairs = pair_photos(left_dir, right_dir, pair_by, max_photo_gap)
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    shared: Optional[CalibrationResult] = None
    report = []
    for index, (left, right, delta) in enumerate(pairs, 1):
        convergence_value = float("inf") if str(convergence).lower() == "auto" else float(convergence)
        calibration = None if calibrate_each or shared is None else shared
        plan = _photo_plan(
            left, right, calibration, convergence_value, color_match, align_level,
            directional_stereo, left_occlusion, right_occlusion, occlusion_feather,
        )
        if shared is None:
            shared = plan.calibration
        output = output_dir / f"{left.stem}_TB.jpg"
        if output.exists() and not overwrite:
            raise FileExistsError(f"输出已存在：{output}")
        if log:
            log(f"照片 {index}/{len(pairs)}：{left.name} ↔ {right.name}，时间差 {delta:+.3f}s")
        command = [
            find_tool("ffmpeg"), "-hide_banner", "-y" if overwrite else "-n",
            "-i", str(left), "-i", str(right),
        ]
        for auxiliary in auxiliary_inputs(plan):
            command += ["-loop", "1", "-i", auxiliary]
        command += [
            "-filter_complex", build_filter(plan, fps=False),
            "-map", "[output]", "-frames:v", "1", "-q:v", "2", "-update", "1", str(output),
        ]
        run_ffmpeg(command)
        outputs.append(output)
        report.append({"left": str(left), "right": str(right), "time_delta": delta, "output": str(output), "calibration": plan.calibration.to_dict()})
        if progress:
            progress(index / len(pairs))
    (output_dir / "photo_pairs.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return outputs
