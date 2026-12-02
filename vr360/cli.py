from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .pipeline import batch_photos, encode_video, make_video_plan


def _percent(value: float) -> None:
    print(f"\r进度：{value * 100:6.2f}%", end="", flush=True)
    if value >= 1:
        print()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="VR360Studio",
        description="双机等距柱状 360° 视频/照片自动同步、球面调平并打包为 7680×3840 Top-Bottom 3DVR。",
    )
    parser.add_argument("--gui", action="store_true", help="启动图形界面")
    sub = parser.add_subparsers(dest="command")

    def stereo_options(p):
        p.add_argument("--no-directional-stereo", action="store_true", help="关闭前后向自动换眼与侧向平滑过渡")
        p.add_argument("--left-occlusion", metavar="PATH", help="左机遮挡 PNG：白色区域用右机画面替换")
        p.add_argument("--right-occlusion", metavar="PATH", help="右机遮挡 PNG：白色区域用左机画面替换")
        p.add_argument("--occlusion-feather", type=float, default=16.0, metavar="PIXELS", help="遮挡遮罩羽化强度，默认 16")

    def video_options(p, output_required=True):
        p.add_argument("left", help="左眼全景视频")
        p.add_argument("right", help="右眼全景视频")
        p.add_argument("-o", "--output", required=output_required, help="输出 MP4")
        p.add_argument("--sync", choices=["auto", "timecode", "audio", "onset"], default="auto")
        p.add_argument("--convergence", default="0", help="立体窗：右眼水平循环位移像素，或 auto")
        p.add_argument("--color-match", action="store_true", help="将右眼 RGB 鲁棒匹配到左眼")
        p.add_argument("--no-level-align", action="store_true", help="关闭右眼 yaw/pitch/roll 球面调平")
        stereo_options(p)
        p.add_argument("--flow-transition", action="store_true", help="斜侧区域使用双向光流中间视点重投影，减少重影（实验）")
        p.add_argument("--flow-width", type=int, default=960, metavar="PIXELS", help="光流分析宽度，默认 960，最低 240")
        p.add_argument("--max-lag", type=float, default=120.0, help="无时间码先验时的最大音频搜索秒数")
        p.add_argument("--min-peak-ratio", type=float, default=1.25, help="GCC-PHAT 主峰/次峰警戒比")

    video = sub.add_parser("video", help="自动同步并生成 3DVR 视频")
    video_options(video)
    video.add_argument("--encoder", default="auto", help="auto/libx265/hevc_nvenc/hevc_qsv/hevc_amf")
    video.add_argument("--quality", type=int, default=18, help="CRF/近似质量值，默认 18")
    video.add_argument("--preview-seconds", type=float, default=0, help="仅输出指定秒数用于检查")
    video.add_argument("--overwrite", action="store_true")

    analyze = sub.add_parser("analyze", help="只分析同步、姿态、错位和视差，输出 JSON")
    video_options(analyze)

    photos = sub.add_parser("photos", help="批量配对左右眼照片并输出 TB JPEG")
    photos.add_argument("left_dir")
    photos.add_argument("right_dir")
    photos.add_argument("-o", "--output-dir", required=True)
    photos.add_argument("--pair-by", choices=["time", "name", "order"], default="time")
    photos.add_argument("--max-photo-gap", type=float, default=5.0)
    photos.add_argument("--convergence", default="0", help="像素值或 auto")
    photos.add_argument("--color-match", action="store_true")
    photos.add_argument("--no-level-align", action="store_true", help="关闭球面调平")
    stereo_options(photos)
    photos.add_argument("--calibrate-each", action="store_true", help="每对照片单独校准（默认复用首对）")
    photos.add_argument("--overwrite", action="store_true")
    return parser


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.gui or not args.command:
        from .gui import run_gui
        run_gui()
        return 0
    try:
        if args.command in ("video", "analyze"):
            plan = make_video_plan(
                args.left, args.right, sync_mode=args.sync, convergence=args.convergence,
                color_match=args.color_match, align_level=not args.no_level_align,
                directional_stereo=not args.no_directional_stereo,
                left_occlusion=args.left_occlusion, right_occlusion=args.right_occlusion,
                occlusion_feather=args.occlusion_feather,
                max_lag=args.max_lag, min_peak_ratio=args.min_peak_ratio,
                flow_transition=args.flow_transition, flow_width=args.flow_width, log=print,
            )
            if args.command == "analyze":
                output = Path(args.output).resolve()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"分析报告：{output}")
            else:
                encode_video(
                    plan, args.output, encoder=args.encoder, quality=args.quality,
                    preview_seconds=args.preview_seconds, overwrite=args.overwrite,
                    log=print, progress=_percent,
                )
        elif args.command == "photos":
            batch_photos(
                args.left_dir, args.right_dir, args.output_dir, pair_by=args.pair_by,
                max_photo_gap=args.max_photo_gap, convergence=args.convergence,
                color_match=args.color_match, align_level=not args.no_level_align,
                directional_stereo=not args.no_directional_stereo,
                left_occlusion=args.left_occlusion, right_occlusion=args.right_occlusion,
                occlusion_feather=args.occlusion_feather,
                calibrate_each=args.calibrate_each, overwrite=args.overwrite,
                log=print, progress=_percent,
            )
        return 0
    except KeyboardInterrupt:
        print("已取消。", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
