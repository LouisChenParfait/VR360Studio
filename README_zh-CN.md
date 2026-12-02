<div align="center">
  <img src="assets/brand_logo.png" alt="VR360 Studio" width="180">
  <br>
  <img src="assets/brand_words.png" alt="VR360 Studio" width="360">

  # VR360 Studio

  **双机 360° 素材自动同步、球面调平与 Top-Bottom 3DVR 合成工具**

  当前版本：v1.5.1 · Windows 64 位独立版 · 中文图形界面
</div>

---

VR360 Studio 面向使用两台全景相机进行立体拍摄的创作者。它将左右机素材对齐并合成为 **7680 × 3840、上半左眼／下半右眼** 的 360° Top-Bottom 3DVR 影片，同时保留照片批量配对与输出能力。

典型设备组合为两台 Insta360 X4／X5、65 mm 双机支架和 GPS Preview Remote。程序也可处理其他具有相同幅面与帧率的 2:1 等距柱状双机素材。

## 主要能力

- **自动时间同步**：优先使用 SMPTE 时间码；无可用时间码时采用 GCC-PHAT 音频同步，以主／次峰比识别纯音周期伪峰，必要时使用 onset 包络兜底。
- **球面对齐调平**：估计右眼 yaw、pitch、roll，校正支架安装造成的水平、俯仰和旋转差异。
- **相位相关校准**：测量支架垂直错位与水平视差，支持手动或自动立体窗。
- **右眼色彩匹配**：可选的 RGB 鲁棒增益与偏移匹配，减轻双机曝光和白平衡差异。
- **前后向自动换眼**：针对双镜头正向／后向的左右关系反转，按观看方向换眼，并在侧向平滑过渡。
- **斜侧光流重投影（实验）**：双向 DIS 光流、前后向一致性与光度置信度、中间视点合成；避免把未配准的斜侧画面直接叠出重影。
- **双机遮挡修补**：通过用户提供的 PNG 遮罩，以另一支相机的对应区域替换本机拍到的幽灵物体；支持羽化。
- **左右目平视预览**：无缝拼接的双路监看，支持播放、拖动、上一帧与下一帧。
- **实时资源监控**：顶部每 2 秒显示整机／本程序内存；NVIDIA 显卡通过 NVML 或 nvidia-smi 显示真实显存与负载。
- **悬停功能说明与动态向导**：鼠标停留时显示作用、选项和推荐；空闲时提示下一步，长任务中持续显示当前阶段、已运行时间与活动状态。
- **预计剩余时间**：底部百分比后显示根据真实进度估算的剩余时间；准备阶段显示已运行时间，完成后显示总用时。
- **无干扰后台处理**：独立版的 FFprobe、音频提取、抽帧、编码器检测、普通编码与光流双进程均在隐藏后台运行，不再逐个弹出空白控制台窗口。
- **照片批量配对**：按拍摄时间、文件名或顺序配对，可复用首对校准结果或逐对校准。
- **本地处理**：素材无需上传，视频解码、滤镜与编码由随包 FFmpeg 完成。

## Windows 独立版使用

### 安装

1. 下载发布包 `VR360Studio-v1.5.1-win-x64.zip`。
2. **完整解压** ZIP，不要直接在压缩包中运行。
3. 双击 `VR360Studio.exe`。
4. 无需安装 Python；请保留整个 `VR360Studio` 目录，不要只复制 exe。

本次构建已在 Windows 11 64 位环境完成启动冒烟测试。首次启动若出现 Windows SmartScreen 提示，请确认发布包来源与 SHA-256 后再决定是否运行。

### 视频快速流程

1. 在“视频合成”页选择左眼和右眼视频，并设置输出 MP4 路径。
2. 点击“载入左右目”，检查双路画面、播放与逐帧预览。
3. 点击“分析素材”，查看同步结果、球面姿态、错位和视差日志。
4. 建议先将“预览秒数”设为 `3`，生成短片检查同步、调平、换眼与遮挡效果。
5. 确认后将“预览秒数”设为 `0`，点击“开始生成 3DVR”。

直接点击“开始生成”也会自动完成分析；单独分析有助于提前检查报告。素材或设置改变后应重新分析。

> 平视预览用于原始左右目监看。完成分析后，预览采用同步起点；最终的球面调平、前后向换眼、遮挡替换、色彩匹配与立体窗在生成影片时应用，并非全部实时叠加到预览中。

### 输出格式

| 项目 | 输出约定 |
|---|---|
| 总幅面 | 7680 × 3840 |
| 布局 | 上半左眼，下半右眼（Top-Bottom） |
| 单眼福面 | 7680 × 1920 |
| 单眼视场 | 等距柱状 360° × 180° |
| 视频编码 | HEVC / H.265，MP4 容器，`hvc1` 标签 |
| 音频 | 优先使用左机音轨；左机无音轨时使用右机音轨，AAC 192 kbps |
| 附加文件 | 同步／校准 JSON 报告与播放器元数据注入提示 TXT |

## 参数说明

### 同步

- `auto`：优先时间码，否则进行音频分析。
- `timecode`：仅使用 SMPTE 时间码；缺失时可退回创建时间。
- `audio`：使用 GCC-PHAT，并在低峰比时评估 onset 兜底。
- `onset`：直接比较音频起振包络。

建议两台相机同时收录清晰的现场声音。完全静音、纯持续音或差异过大的音轨可能降低同步可靠性；请检查分析报告中的方法、主／次峰比、置信度与重叠时长。

### 立体窗

`0` 表示不做额外水平循环位移；`auto` 使用分析得到的水平视差；也可输入像素值微调。该操作采用全景水平循环位移，不会在左右边缘留下黑边。

### 右眼色彩匹配

以左眼为参考，对右眼 RGB 通道估计增益和偏移，使两支相机的亮度与色彩更接近。它不会恢复已经 clipping 的高光，也不能代替统一曝光、白平衡和 Picture Profile 的拍摄设置。

### 质量

默认值为 `18`。这是编码质量参数，不是分辨率或百分比：**数值越低，通常质量越高、文件越大、编码负担也更高**。不同编码器的数值并不严格等价，硬件编码器会在内部做相应映射。建议先用 3 秒短片比较，再决定正式输出参数。

### 编码器

- `auto`：依次实测 NVIDIA NVENC、Intel QSV、AMD AMF，均不可用时使用软件 `libx265`。
- 也可明确选择 `libx265`、`hevc_nvenc`、`hevc_qsv` 或 `hevc_amf`。
- 硬件加速是否可用取决于显卡、驱动与 FFmpeg 支持；8K 编码仍需足够内存、磁盘空间和处理时间。

### 前后向换眼与遮挡遮罩

默认启用方向性立体处理：前后方向选择正确的左右关系，侧向渐变至共同的单眼混合，避免突然换眼。普通模式不会计算光流，因此适合快速输出，但斜侧近景仍可能保留双轮廓。

如需遮挡修补，分别提供左机与右机 PNG 遮罩：**白色表示使用另一支相机替换，黑色表示保留本机画面**。右眼遮罩会跟随球面校正；“遮罩羽化”控制替换边缘的柔和程度。遮罩质量取决于双机配准，复杂遮挡、运动视差与曝光差异仍可能留下痕迹。

### 斜侧光流重投影防重影（实验）

普通方向过渡会把两机斜侧画面逐渐交叉混合；当物体存在视差时，即使另一机只占较低权重，也可能出现第二个轮廓。启用“斜侧光流重投影防重影”后，程序会：

1. 在同步、球面调平、色彩匹配和遮挡替换之后取得未混合的左右机画面。
2. 逐帧计算双向 DIS 光流，并用前后向一致性及光度误差判断匹配置信度。
3. 正／背面保留原立体；从偏离正向约 60° 开始渐进过渡，斜侧方向以逐渐缩小的虚拟基线重投影到中间视点。
4. 正侧面使用固定的单侧参考相机作为清晰锚点，左右眼在该方向汇合为单目画面，避免不可靠的 50/50 光流混合和参考相机切换接缝。
5. 在遮挡或匹配不可靠区域回退到单机画面，避免直接叠加重影。
6. 在光流处理完成后再应用立体窗水平循环位移。

“光流分析宽度”默认 `960`。较低值速度较快但细节对应能力较弱；较高值可能改善细节，但会增加计算量。该模式需要逐帧重绘完整 8K 画面，**明显慢于普通模式，不能实时处理**，务必先输出 3 秒片段检查。严重遮挡、快速运动和无纹理区域仍可能出现局部拉伸或变形；发布前应在目标 VR 播放器中检查连续播放、局部稳定性和立体舒适度。

## 照片批量处理

1. 切换到“照片批量配对”页。
2. 分别选择左右眼照片目录和输出目录。
3. 选择配对方式：时间、文件名或顺序。
4. 按需启用色彩匹配、球面调平、方向性立体和遮挡遮罩。
5. 默认复用首对照片的校准；支架状态变化时，可启用每对单独校准。

支持扩展名：`.jpg`、`.jpeg`、`.png`、`.tif`、`.tiff`、`.webp`、`.insp`。输出为 `*_TB.jpg`，同时生成 `photo_pairs.json` 配对与校准报告。

## VR 播放器元数据

程序会写入普通 MP4 立体与投影标签，但不同播放器对 Google spherical XMP 的支持不同。如果播放器没有自动识别为 360° Top-Bottom，请查看输出旁的 `*.metadata.txt`，其中包含可直接修改路径后使用的 ExifTool 命令。

核心字段为：

```text
Spherical=true
Stitched=true
ProjectionType=equirectangular
StereoMode=top-bottom
```

## 从源码运行

需要可用的 64 位 Python 3.12／3.13／3.14，以及 FFmpeg／FFprobe。Windows 独立版已随包提供这两个组件；从源码运行或构建时，请按 `tools/ffmpeg/README.md` 下载并放置 Windows 二进制，或通过 `VR360_FFMPEG` 和 `VR360_FFPROBE` 环境变量指定其他安装。为避免超过 GitHub 单文件限制，源码仓库不直接提交 FFmpeg 可执行文件。

### Windows 自动安装与启动

1. 双击 `安装 VR360Studio 依赖.bat`，或直接运行 `install_windows.bat`。安装器会**实际测试** Python 3.12、3.13、3.14、`python` 和 `py`，自动选择能运行的解释器；失效的启动器登记会被跳过。
2. 双击 `启动 VR360Studio.bat`，或直接运行 `run_windows.bat`。专用环境缺失、损坏或缺少依赖时，启动器会自动修复。
3. 安装依赖需要网络；创建虚拟环境本身不需要网络，也不占用显存。

安装器使用 `venv --clear` 重建项目内的 `.venv`，不会修改系统 Python。如果提示找不到可用 Python，请从 [python.org](https://www.python.org/downloads/windows/) 修复或重新安装 64 位 Python 3.12–3.14，并保留 Python Launcher、venv 与 Tkinter 组件。旧版 Python 的登记路径失效时，仅重新安装依赖无法修复，需修复 Python 或让安装器选择其他可用版本。

也可手动执行以下命令（以 Python 3.12 为例）：

```bat
py -3.12 -m venv --clear .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe VR360Studio.py --gui
```

### 命令行示例

```bat
.venv\Scripts\python.exe VR360Studio.py analyze left.mp4 right.mp4 -o output.mp4
.venv\Scripts\python.exe VR360Studio.py video left.mp4 right.mp4 -o output.mp4 --preview-seconds 3
.venv\Scripts\python.exe VR360Studio.py video left.mp4 right.mp4 -o output.mp4 --convergence auto --color-match
.venv\Scripts\python.exe VR360Studio.py video left.mp4 right.mp4 -o output_flow.mp4 --preview-seconds 3 --flow-transition --flow-width 960
.venv\Scripts\python.exe VR360Studio.py photos left_photos right_photos -o photos_TB --pair-by time
```

查看完整参数：

```bat
.venv\Scripts\python.exe VR360Studio.py --help
```

## 测试与 Windows 构建

运行自动测试：

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

一键安装构建依赖、运行测试、生成 onedir 独立版并打包 ZIP 与 SHA-256 校验文件：

```bat
build_windows.bat
```

也可手动构建：

```bat
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean VR360Studio.spec
```

构建结果位于 `dist/VR360Studio/`，ZIP 与 SHA-256 文件位于 `release/`。手动执行 PyInstaller 后，可运行 `.venv\Scripts\python.exe package_release.py` 生成发布包。分发时请保留整个目录，包括 `_internal/assets`、`_internal/tools/ffmpeg` 与其他依赖文件。

## 项目结构

```text
VR360Studio.py             程序入口
VR360Studio.spec           PyInstaller onedir 配置
build_windows.bat          Windows 一键构建脚本
package_release.py         ZIP 发布包与 SHA-256 生成脚本
vr360/
  gui.py                   中文图形界面与交互
  gui_status.py            悬停帮助、动态向导与任务时间反馈
  monitor.py               内存、NVML／nvidia-smi 显存监测与进度估算
  preview.py               双路左右目预览
  pipeline.py              同步、校准、TB 合成与照片批处理
  flow.py                  双向光流、置信度与中间视点合成
  flow_encode.py           光流逐帧 RGB 管道与视频编码
  sync.py                  时间码、GCC-PHAT 与 onset 同步
  alignment.py             球面姿态估计与校正
  calibrate.py             相位相关与色彩匹配
  media.py                 FFmpeg 调用与媒体信息
assets/                    品牌、图标和方向性立体遮罩
tools/ffmpeg/              Windows FFmpeg 与 FFprobe
tests/                     自动测试
requirements.txt           运行依赖
requirements-build.txt     构建依赖
THIRD_PARTY_NOTICES.md     第三方组件说明
```

## 隐私与限制

- 所有素材均在本机处理，程序不会主动上传视频、照片或音频。
- 输入左右视频必须具有一致幅面与帧率；程序会对不一致的输入给出错误提示。
- 自动同步与几何校准是辅助工具。运动场景、纯音、静音、严重曝光差异或支架位移可能需要人工检查与调整。
- 在发布正式长片前，请始终先生成短片，并在目标 VR 播放器中检查左右眼、水平、后方视角与元数据识别。

## 第三方组件

本项目使用 FFmpeg、NumPy、SciPy、Pillow、OpenCV 与 PyInstaller（构建时）。随包 FFmpeg 9.0.2 essentials build 来自 gyan.dev，采用 GPLv3；对应说明和许可入口见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。各组件权利归其各自作者所有。

## 许可证

**本项目源代码尚未指定开源许可证。** 在添加 `LICENSE` 前，公开仓库并不自动授予他人复制、修改或再发布本项目源代码的许可。FFmpeg 与其他第三方组件仍分别遵循其自身许可证。
