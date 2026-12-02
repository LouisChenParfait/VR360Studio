<div align="center">
  <img src="assets/brand_logo.png" alt="VR360 Studio" width="180">
  <br>
  <img src="assets/brand_words.png" alt="VR360 Studio" width="360">

  # VR360 Studio

  **Automatic dual-camera 360° footage synchronization, spherical leveling, and Top-Bottom 3DVR compositing**

  Current version: v1.5.1 · Windows 64-bit standalone · Chinese-language GUI
</div>

[简体中文](README_zh-CN.md) | English

---

VR360 Studio is built for creators shooting stereoscopic 360° video with two panoramic cameras. It aligns the left- and right-eye footage and composites it into a **7680 × 3840 Top-Bottom 3DVR** movie — left eye on top, right eye on the bottom — while also retaining batch pairing and export for photos.

The typical rig is two Insta360 X4/X5 cameras on a 65 mm dual-camera mount with a GPS Preview Remote. Other dual-camera equirectangular 2:1 sources with matching resolution and frame rate can be used as well.

> **Final output demo:** [`SAMPLE_SPATIAL_AMBIX_4.mp4`](https://github.com/LouisChenParfait/VR360Studio/releases/download/v1.5.1/SAMPLE_SPATIAL_AMBIX_4.mp4) — 7680 × 3840 HEVC video with a 4-channel AmbiX audio track, 3 min 48 s. Download it from the v1.5.1 Release to see and hear the finished result.

![Platform](https://img.shields.io/badge/platform-Windows%2064-bit-blue) ![Python](https://img.shields.io/badge/Python-3.12%2B-yellow) ![Output](https://img.shields.io/badge/output-7680%C3%973840%20TB-green) ![Audio](https://img.shields.io/badge/audio-AmbiX%204ch-purple)

## Features

- **Automatic time synchronization** — prefers SMPTE timecode; falls back to GCC-PHAT audio sync with main/secondary peak ratio detection to reject periodic-tone false peaks, and onset envelopes as a last resort.
- **Spherical alignment and leveling** — estimates right-eye yaw, pitch, and roll to correct mount-induced tilt, elevation, and rotation differences.
- **Phase-correlation calibration** — measures vertical mount offset and horizontal parallax, with manual or automatic stereo window.
- **Right-eye color matching** — optional robust RGB gain and offset matching to reduce exposure and white-balance mismatch between the two cameras.
- **Automatic forward/backward eye swapping** — corrects left/right inversion when the dual-lens rig faces forward or backward, with a smooth transition through side views.
- **Optical-flow reprojection for oblique-side ghosting (experimental)** — bidirectional DIS flow, forward/backward consistency and photometric confidence, and intermediate-view synthesis; avoids simply stacking unregistered oblique-side frames into a double image.
- **Dual-camera occlusion repair** — user-supplied PNG masks let the other camera's corresponding region replace ghost objects captured by one camera; supports feathering.
- **Side-by-side left/right-eye preview** — seamless dual-stream monitoring with playback, scrubbing, and frame stepping.
- **Live resource monitoring** — whole-machine and per-process memory every 2 seconds in the header; NVIDIA GPUs show real VRAM and utilization via NVML or nvidia-smi.
- **Hover help and dynamic wizard** — tooltips explain purpose, options, and recommendations on hover; idle prompts suggest the next step, and long tasks keep showing the current stage, elapsed time, and activity.
- **Estimated time remaining** — shown as a percentage with a real-progress-based estimate at the bottom; preparation shows elapsed time, and completion shows total time.
- **Unattended background processing** — in the standalone build, FFprobe, audio extraction, frame sampling, encoder probing, normal encoding, and the two-process optical-flow path all run hidden, without popping up empty console windows.
- **Batch photo pairing** — pair by capture time, filename, or order; reuse the first pair's calibration or calibrate each pair separately.
- **Local processing** — footage never leaves the machine; decoding, filtering, and encoding are handled by the bundled FFmpeg.

## Standalone Windows build

### Installation

1. Download `VR360Studio-v1.5.1-win-x64.zip` from the [v1.5.1 Release](https://github.com/LouisChenParfait/VR360Studio/releases/tag/v1.5.1).
2. **Extract the ZIP completely** — do not run anything from inside the archive.
3. Double-click `VR360Studio.exe`.
4. Python is not required. Keep the whole `VR360Studio` directory; do not copy out the exe on its own.

This build passed a launch smoke test on Windows 11 64-bit. On first launch Windows SmartScreen may warn; verify the package origin and SHA-256 before deciding to run it.

| File | SHA-256 |
| --- | --- |
| `VR360Studio-v1.5.1-win-x64.zip` | `144b80d70b2e238c0db6863d3703af89427150137816c83424ddbcbe83d7ca05` |

### Quick video workflow

1. On the **Video Compositing** tab, select the left- and right-eye videos and set the output MP4 path.
2. Click **Load Left/Right Eyes** to inspect both streams, play back, and step through frames.
3. Click **Analyze Footage** to review synchronization, spherical pose, offset, and parallax logs.
4. Set **Preview Seconds** to `3` and generate a short clip to check sync, leveling, eye swapping, and occlusion repair.
5. Once satisfied, set **Preview Seconds** to `0` and click **Start 3DVR Generation**.

Clicking **Start Generation** directly also runs analysis automatically, but analyzing first helps catch problems in the report. Re-analyze whenever footage or settings change.

> The flat preview is for raw left/right-eye monitoring. After analysis, preview starts at the sync point; spherical leveling, directional eye swapping, occlusion replacement, color matching, and the stereo window are applied during final rendering, not all in real time in the preview.

### Output format

| Item | Convention |
| --- | --- |
| Frame size | 7680 × 3840 |
| Layout | Top-Bottom — left eye on top, right eye on bottom |
| Per-eye frame | 7680 × 1920 |
| Per-eye projection | Equirectangular 360° × 180° |
| Video codec | HEVC / H.265 in MP4, `hvc1` tag |
| Audio | Left camera track preferred; right camera track if left has none; AAC 192 kbps |
| Additional files | Sync/calibration JSON report and a TXT with player metadata injection hints |

## Parameter reference

### Synchronization

- `auto` — timecode first, otherwise audio analysis.
- `timecode` — SMPTE timecode only; falls back to creation time if missing.
- `audio` — GCC-PHAT with onset fallback when the peak ratio is low.
- `onset` — direct comparison of audio onset envelopes.

Record clear live sound on both cameras. Fully silent footage, sustained pure tones, or very dissimilar tracks can reduce sync reliability; check the analysis report for method, main/secondary peak ratio, confidence, and overlap duration.

### Stereo window

`0` applies no extra horizontal cyclic shift; `auto` uses the measured horizontal parallax; a pixel value can be entered for manual fine-tuning. The operation is a cyclic horizontal shift of the panorama, so it leaves no black bars at the left/right edges.

### Right-eye color matching

Using the left eye as reference, robust per-channel RGB gain and offset are estimated for the right eye to bring brightness and color closer together. It cannot recover clipped highlights and is no substitute for matching exposure, white balance, and Picture Profile settings in-camera.

### Quality

The default is `18`. This is an encoder quality setting, **not** resolution or a percentage: **lower values generally mean higher quality, larger files, and heavier encode load**. Values are not strictly equivalent across encoders; hardware encoders map them internally. Compare a 3-second clip first before choosing a final value.

### Encoder

- `auto` — benchmarks NVIDIA NVENC, Intel QSV, and AMD AMF in order, falling back to software `libx265`.
- You can also select `libx265`, `hevc_nvenc`, `hevc_qsv`, or `hevc_amf` explicitly.
- Hardware acceleration depends on GPU, driver, and FFmpeg support; 8K encoding still needs sufficient RAM, disk space, and time.

### Directional eye swapping and occlusion masks

Directional stereo processing is on by default: the correct left/right relationship is chosen for forward/backward views and gradually blends toward a common monoscopic mix through side views, avoiding abrupt swaps. Normal mode does not compute optical flow, so it is fast, though oblique close-ups may retain double contours.

For occlusion repair, supply separate PNG masks for the left and right cameras: **white means replace with the other camera, black means keep this camera's image**. The right-eye mask follows spherical correction; **mask feathering** controls how soft the replacement edge is. Mask quality depends on dual-camera registration — complex occlusions, motion parallax, and exposure differences may still leave traces.

### Optical-flow ghosting prevention for oblique views (experimental)

Normal directional transitions cross-fade the two cameras' oblique views. When objects have parallax, a second contour can appear even at low weight from the other camera. With **Optical-Flow Reprojection** enabled, the program:

1. Takes the unblended left/right camera frames after sync, spherical leveling, color matching, and occlusion replacement.
2. Computes bidirectional DIS optical flow per frame, using forward/backward consistency and photometric error to judge match confidence.
3. Keeps native stereo for front/back views; from roughly 60° off-axis it progressively transitions, reprojecting toward an intermediate viewpoint with a shrinking virtual baseline in oblique directions.
4. Uses a fixed single-sided reference camera as a sharp anchor at side views, converging left/right eyes to a monoscopic image there — avoiding unreliable 50/50 flow blending and reference-switch seams.
5. Falls back to a single camera in occluded or unreliable-match regions instead of stacking frames into a ghost image.
6. Applies the stereo-window cyclic shift only after optical-flow processing.

**Flow analysis width** defaults to `960`. Lower is faster but matches detail more weakly; higher may improve detail at the cost of computation. This mode redraws the full 8K frame per frame, so it is **much slower than normal mode and cannot run in real time** — always export a 3-second test first. Severe occlusion, fast motion, and textureless areas can still produce local stretching or warping; check continuous playback, local stability, and stereo comfort in the target VR player before releasing a final film.

## Batch photo processing

1. Switch to the **Photo Batch Pairing** tab.
2. Select the left- and right-eye photo directories and an output directory.
3. Choose a pairing method: time, filename, or order.
4. Enable color matching, spherical leveling, directional stereo, and occlusion masks as needed.
5. By default, the first pair's calibration is reused; enable per-pair calibration when the rig setup changes.

Supported extensions: `.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff`, `.webp`, `.insp`. Output is `*_TB.jpg`, together with a `photo_pairs.json` pairing and calibration report.

## VR player metadata

The program writes standard MP4 stereo and projection tags, but players vary in Google spherical XMP support. If the player does not detect a 360° Top-Bottom video automatically, check the `*.metadata.txt` file next to the output — it contains a ready-to-use ExifTool command with the path filled in.

Core fields:

```text
Spherical=true
Stitched=true
ProjectionType=equirectangular
StereoMode=top-bottom
```

## Running from source

Requires a working 64-bit Python 3.12 / 3.13 / 3.14 and FFmpeg / FFprobe. The Windows standalone build bundles both; for source runs or builds, follow `tools/ffmpeg/README.md` to download and place the Windows binaries, or use the `VR360_FFMPEG` and `VR360_FFPROBE` environment variables to point at an existing installation. FFmpeg executables are intentionally not committed to keep the repository under GitHub's per-file size limit.

### Windows install and launch

1. Double-click `安装 VR360Studio 依赖.bat` (or run `install_windows.bat`). The installer **actually tests** Python 3.12, 3.13, 3.14, `python`, and `py`, then picks a working interpreter; broken launcher registrations are skipped.
2. Double-click `启动 VR360Studio.bat` (or run `run_windows.bat`). If the dedicated environment is missing, damaged, or incomplete, the launcher repairs it automatically.
3. Installing dependencies needs network access; creating the virtual environment itself does not, and consumes no GPU memory.

The installer rebuilds the project-local `.venv` with `venv --clear` and does not modify the system Python. If no usable Python is found, repair or reinstall 64-bit Python 3.12–3.14 from [python.org](https://www.python.org/downloads/windows/) with the Python Launcher, venv, and Tkinter components kept. Stale registry paths for older Python versions cannot be fixed by reinstalling packages alone — repair Python or let the installer choose another version.

Manual setup (Python 3.12 example):

```bat
py -3.12 -m venv --clear .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe VR360Studio.py --gui
```

### CLI examples

```bat
.venv\Scripts\python.exe VR360Studio.py analyze left.mp4 right.mp4 -o output.mp4
.venv\Scripts\python.exe VR360Studio.py video left.mp4 right.mp4 -o output.mp4 --preview-seconds 3
.venv\Scripts\python.exe VR360Studio.py video left.mp4 right.mp4 -o output.mp4 --convergence auto --color-match
.venv\Scripts\python.exe VR360Studio.py video left.mp4 right.mp4 -o output_flow.mp4 --preview-seconds 3 --flow-transition --flow-width 960
.venv\Scripts\python.exe VR360Studio.py photos left_photos right_photos -o photos_TB --pair-by time
```

Full options:

```bat
.venv\Scripts\python.exe VR360Studio.py --help
```

## Tests and Windows build

Run the automated tests:

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

One-command install of build dependencies, test run, onedir standalone build, ZIP packaging, and SHA-256 generation:

```bat
build_windows.bat
```

Or build manually:

```bat
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean VR360Studio.spec
```

Results land in `dist/VR360Studio/`; the ZIP and SHA-256 file land in `release/`. After a manual PyInstaller run, use `.venv\Scripts\python.exe package_release.py` to produce the release package. When distributing, keep the whole directory, including `_internal/assets`, `_internal/tools/ffmpeg`, and other dependencies.

## Project structure

```text
VR360Studio.py              Entry point
VR360Studio.spec            PyInstaller onedir configuration
build_windows.bat           One-command Windows build script
package_release.py          ZIP release package and SHA-256 generator
vr360/
  gui.py                    Chinese GUI and interactions
  gui_status.py             Hover help, dynamic wizard, task-time feedback
  monitor.py                Memory, NVML/nvidia-smi VRAM monitoring, ETA
  preview.py                Side-by-side left/right-eye preview
  pipeline.py               Sync, calibration, TB compositing, batch photos
  flow.py                   Bidirectional flow, confidence, intermediate views
  flow_encode.py            Per-frame RGB optical-flow pipeline and encoding
  sync.py                   Timecode, GCC-PHAT, onset synchronization
  alignment.py              Spherical pose estimation and correction
  calibrate.py              Phase correlation and color matching
  media.py                  FFmpeg calls and media information
assets/                     Branding, icons, directional stereo masks
tools/ffmpeg/               Windows FFmpeg and FFprobe (binaries not committed)
tests/                      Automated tests
requirements.txt            Runtime dependencies
requirements-build.txt      Build dependencies
THIRD_PARTY_NOTICES.md      Third-party component notices
```

## Privacy and limitations

- All footage is processed locally; the program never uploads video, photos, or audio on its own.
- Left and right input videos must share the same resolution and frame rate; mismatches produce an error.
- Automatic sync and geometric calibration are aids. Motion-heavy scenes, pure tones, silence, large exposure differences, or rig movement may require manual inspection and adjustment.
- Always generate a short test first and check eye order, leveling, rear views, and metadata detection in the target VR player before releasing a final film.

## Third-party components

VR360 Studio uses FFmpeg, NumPy, SciPy, Pillow, OpenCV, and PyInstaller (build only). The bundled FFmpeg 9.0.2 essentials build from gyan.dev is GPLv3; notices and license entry points are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). All components remain under their respective authors' rights.

## License

**No open-source license has been specified for this project's source code.** Publishing this repository does not by itself grant others permission to copy, modify, or redistribute the source code until a `LICENSE` file is added. FFmpeg and other third-party components remain subject to their own licenses.
