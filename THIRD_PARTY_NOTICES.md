# 第三方组件说明

VR360 Studio 的独立 Windows 发布包包含或依赖以下第三方组件。本文件不改变各组件原有许可证，也不代表本项目源代码已经选择开源许可证。

## FFmpeg / FFprobe

- 随包版本：FFmpeg 9.0.2 essentials build（`9.0.2-essentials_build-www.gyan.dev`）。
- Windows 二进制来源：https://www.gyan.dev/ffmpeg/builds/
- FFmpeg 项目与源代码：https://ffmpeg.org/ 和 https://github.com/FFmpeg/FFmpeg
- 该 gyan.dev 构建为 64 位静态版本，构建页面标明其采用 **GNU GPL v3**；实际二进制配置包含 `--enable-gpl` 与 `--enable-version3`。
- GPL v3 全文见 `licenses/FFmpeg-COPYING.GPLv3.txt`。
- 分发 FFmpeg 二进制时，请同时保留其许可文本，并按 GPL v3 要求提供对应源代码及构建信息的获取方式。这里提供的链接用于说明来源；公开发布者应自行核对该具体构建的完整对应源代码与再分发义务。

## Python 科学计算与图像组件

| 组件 | 用途 | 项目地址 | 许可证 |
|---|---|---|---|
| NumPy | 数值计算、FFT 与数组处理 | https://numpy.org/ | BSD-3-Clause |
| SciPy | 信号分析、相位相关与音频同步 | https://scipy.org/ | BSD-3-Clause |
| Pillow | 图像、EXIF、品牌资源与遮罩处理 | https://python-pillow.org/ | HPND（MIT-CMU 系列许可） |
| OpenCV | 双路视频预览与图像处理 | https://opencv.org/ | Apache-2.0（OpenCV 4.5.0 及以后） |

这些组件还可能带有各自的第三方依赖与许可文本。源代码构建时，可在对应 Python 包的发行信息中查看完整版权与许可；重新分发时应保留适用声明。

## 构建工具

PyInstaller 用于生成 Windows 独立目录版，采用 GPLv2 或更高版本并带有 bootloader 例外。项目与许可信息：https://pyinstaller.org/ 和 https://github.com/pyinstaller/pyinstaller

## 品牌资源

`assets/` 中的 VR360 Studio／博飞文化品牌图形不属于上述第三方组件。其使用与再分发权利由项目所有者另行规定。
