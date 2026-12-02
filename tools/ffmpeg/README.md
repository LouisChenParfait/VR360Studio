# FFmpeg / FFprobe

Windows 源码运行与独立版构建需要 `ffmpeg.exe` 和 `ffprobe.exe`。

正式 Windows 发行 ZIP 已包含这两个组件，无需另行安装。为避免超过 GitHub 普通仓库的单文件大小限制，本目录不提交可执行文件。

## 下载与放置

1. 打开 gyan.dev 的 FFmpeg 构建页面：https://www.gyan.dev/ffmpeg/builds/
2. 下载 FFmpeg **9.0.2 essentials build**，或兼容的更新版本。
3. 解压下载包。
4. 将 bin 目录中的 `ffmpeg.exe` 与 `ffprobe.exe` 复制到本目录，使路径为：

```text
tools/ffmpeg/ffmpeg.exe
tools/ffmpeg/ffprobe.exe
```

5. 源码运行时也可不复制文件，改用 `VR360_FFMPEG` 与 `VR360_FFPROBE` 环境变量指定其完整路径。
6. 构建独立版前必须按上述目录放置两个 exe；`build_windows.bat` 会预先检查。

本次正式发行包使用的版本为 `9.0.2-essentials_build-www.gyan.dev`。该构建采用 GPLv3，来源、许可和再分发注意事项见仓库根目录的 `THIRD_PARTY_NOTICES.md` 与 `licenses/FFmpeg-COPYING.GPLv3.txt`。
