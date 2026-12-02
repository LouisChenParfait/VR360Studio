"""Top banner resource cards, contextual guidance, and task-time feedback."""

from __future__ import annotations

import queue
import time
import tkinter as tk

from .monitor import (
    GPUReading,
    MemoryReading,
    ProgressEstimator,
    ResourceMonitor,
    format_hms,
)


def guide(role: str, choices: str, recommendation: str) -> str:
    return f"作用：{role}\n选项：{choices}\n推荐：{recommendation}"


HELP_BY_VARIABLE = {
    "left": guide(
        "选择左机视频或左眼照片目录。",
        "视频须同规格；照片支持 JPG／PNG／TIFF／INSP。",
        "确认 L／R 未选反，优先用相机原始素材。",
    ),
    "right": guide(
        "选择右机视频或右眼照片目录。",
        "左右录制起点可不同，程序会计算同步偏移。",
        "不要单独裁切、变速或重新构图。",
    ),
    "output": guide(
        "设置输出 MP4 或照片目录。",
        "视频 MP4；照片 *_TB.jpg；报告随输出保存。",
        "用本地高速盘，先生成 3 秒短片。",
    ),
    "sync": guide(
        "对齐双机起点，让同一时刻进入左右眼。",
        "auto 自动；timecode 时间码；audio 音频；onset 起振。",
        "通常 auto；纯音／静音先看峰比，再试 onset。",
    ),
    "convergence": guide(
        "水平循环位移全景，调整屏幕前后感。",
        "0 不位移；auto 用分析视差；正负像素手动微调。",
        "先用 0／auto 输出 3 秒，以舒适为准。",
    ),
    "encoder": guide(
        "H.265 编码，影响速度与细节。",
        "auto 自动；NVENC N 卡；QSV Intel；AMF AMD；libx265 CPU。",
        "优先 auto；显存不足选 libx265。",
    ),
    "quality": guide(
        "控制编码质量与体积，不改变分辨率。",
        "12–16 高质量；18 默认；20–24 更省空间。",
        "从 18 开始；母版试 16，先用短片比较。",
    ),
    "preview": guide(
        "只生成开头若干秒，低成本检查效果。",
        "0 完整影片；大于 0 为测试秒数。",
        "先设 3，确认后改回 0。",
    ),
    "color": guide(
        "以左眼为参考，匹配右眼 RGB 增益与偏移。",
        "减轻亮度／色温差；不能恢复过曝颜色。",
        "双机曝光或白平衡不一致时开启。",
    ),
    "align": guide(
        "校正右眼 yaw／pitch／roll，统一水平朝向。",
        "开启球面调平；关闭则不校正安装姿态。",
        "双机支架拍摄保持开启。",
    ),
    "overwrite": guide(
        "决定同名输出存在时是否替换。",
        "关闭停止；开启覆盖旧文件。",
        "平时关闭，确认旧文件无用再开启。",
    ),
    "flow": guide(
        "用双向光流和中间视点减少斜侧重影。",
        "速度较慢；严重遮挡／快速运动仍可能变形。",
        "改善斜侧重影时开启，先试 3 秒。",
    ),
    "flow_width": guide(
        "设置光流分析宽度，影响细节、速度与内存。",
        "480–720 偏速度；960 平衡；1280–1920 偏细节。",
        "先用 960；快速测试用 480／720。",
    ),
    "directional": guide(
        "修正前后左右反转，并在侧向平滑过渡。",
        "开启自动换眼；关闭固定左右布局。",
        "双机全景保持开启；斜侧可再开光流。",
    ),
    "left_mask": guide(
        "PNG 标出左机被另一相机／支架遮挡处。",
        "白色用另一机替换；黑色保留本机。",
        "确有幽灵物体时使用，并检查边缘。",
    ),
    "right_mask": guide(
        "PNG 标出右机遮挡，并跟随姿态校正。",
        "白色替换；黑色保留。",
        "左右遮罩分别绘制，不要复用同一张。",
    ),
    "feather": guide(
        "柔化遮挡替换边缘。",
        "0 硬边；16 默认；越大过渡越宽。",
        "从 16 开始；边缘明显试 24–32。",
    ),
    "pair": guide(
        "决定左右照片配对方式。",
        "time 拍摄时间；name 文件名；order 顺序。",
        "优先 time；时间不可靠再用 name／order。",
    ),
    "gap": guide(
        "限制按时间配对允许的最大时间差。",
        "单位秒，默认 5；遥控同步可设更小。",
        "出现误配就减小。",
    ),
    "each": guide(
        "选择复用首对校准或逐对重校准。",
        "关闭更快更一致；开启适应支架变化。",
        "固定支架关闭；调整支架后开启。",
    ),
}


STATIC_HELP = {
    "同步": "sync",
    "立体窗 px / auto": "convergence",
    "编码器": "encoder",
    "质量": "quality",
    "预览秒数（0=完整）": "preview",
    "光流分析宽度": "flow_width",
    "遮罩羽化（像素）": "feather",
    "配对方式": "pair",
    "最大时间差（秒）": "gap",
    "左机遮挡 PNG": "left_mask",
    "右机遮挡 PNG": "right_mask",
}


ACTION_HELP = {
    "分析素材": guide(
        "预检同步、姿态、错位与视差，保存 JSON。",
        "只分析不生成；直接生成也会自动分析。",
        "新素材或改设置后先分析。",
    ),
    "开始生成 3DVR  →": guide(
        "自动分析并输出 8K 上左下右影片。",
        "预览 0 为完整；大于 0 为测试片段。",
        "先用 3 秒确认，再输出完整影片。",
    ),
    "开始批量生成  →": guide(
        "批量配对左右照片并输出 TB JPEG。",
        "可复用首对或逐对校准，支持色彩与遮挡。",
        "先检查配对报告和少量输出。",
    ),
    "取消": guide(
        "安全停止当前分析、编码或照片任务。",
        "编码器需完成当前写入，取消未必瞬间完成。",
        "用“取消”并等待，不要强制结束进程。",
    ),
    "清空": guide("清空下方日志显示。", "只清界面，不删除报告或输出。", "排查前可先复制日志。"),
    "↻  载入左右目": guide(
        "生成可双眼平视的无缝左右目预览。",
        "分析后再载入，会采用同步起点。",
        "预览不叠加最终全部渲染效果。",
    ),
    "上一帧": guide("向回移动一帧。", "逐帧检查同步和快速运动。", "配合下一帧比较双机同时刻。"),
    "下一帧": guide("向前移动一帧。", "逐帧检查同步和快速运动。", "配合上一帧比较双机同时刻。"),
    "▶  播放": guide(
        "播放／暂停左右目平视预览。",
        "支持原始时间或分析后的同步起点。",
        "最终调平、换眼、光流以短片为准。",
    ),
}


SECTION_HELP = {
    "sources": guide(
        "选择双机素材并设置输出位置。",
        "左右不能同文件；视频幅面／帧率须一致。",
        "先选素材，再载入预览或分析。",
    ),
    "calibration": guide(
        "集中设置同步、立体窗、编码与调平。",
        "悬停具体选项可查看差异和推荐。",
        "新素材先默认生成 3 秒。",
    ),
    "preview": guide(
        "左右目无缝并置，便于双眼平视检查。",
        "支持播放、暂停、拖动时间轴与逐帧步进。",
        "最终调平、换眼和光流请用短片检查。",
    ),
    "spatial": guide(
        "设置前后换眼与双机遮挡修补。",
        "方向性立体换眼；PNG 遮罩修幽灵物体。",
        "换眼保持开启；确有遮挡再加遮罩。",
    ),
    "pairing": guide(
        "设置照片配对、色彩与校准复用。",
        "time／name／order；可逐对重新校准。",
        "固定支架按时间配对并复用校准。",
    ),
    "log": guide(
        "显示步骤、同步指标、校准与 FFmpeg 输出。",
        "顶部看概览，这里核对细节与错误。",
        "长任务看日志增长；失败保留末尾错误。",
    ),
    "progress": guide(
        "显示真实进度与估算剩余时间。",
        "准备阶段看已运行；有样本后显示倒计时。",
        "8K／光流耗时较长，估算随速度变化。",
    ),
}


class StatusCenter:
    def __init__(self, app, colors: dict[str, str], fonts: tuple[str, str]) -> None:
        self.app = app
        self.root = app.root
        self.colors = colors
        self.font, self.mono = fonts
        self.memory_var = tk.StringVar(value="读取中…")
        self.memory_detail_var = tk.StringVar(value="等待首次系统采样")
        self.gpu_var = tk.StringVar(value="检测中…")
        self.gpu_detail_var = tk.StringVar(value="正在查询显卡监控接口")
        self.context_title_var = tk.StringVar(value="智能向导 / 等待操作")
        self.context_var = tk.StringVar(value="正在准备功能说明与状态提示…")
        self.activity_var = tk.StringVar(value="● READY")
        self.eta_var = tk.StringVar(value="预计还需 —")
        self.resource_queue: queue.Queue = queue.Queue()
        self.monitor = ResourceMonitor(self.resource_queue)
        self.estimator = ProgressEstimator()
        self.hover_text: str | None = None
        self.task_kind = "idle"
        self.task_state = "idle"
        self.task_stage = "等待素材"
        self.started_at: float | None = None
        self.finished_elapsed: float | None = None
        self.progress_value = 0.0
        self.last_log = ""
        self.closed = False
        self.last_context_second = -1

    def build(self, parent) -> None:
        c = self.colors
        panel = tk.Frame(parent, bg=c["BG"])
        panel.pack(fill="x", padx=22, pady=(2, 9))
        panel.columnconfigure(0, weight=0)
        panel.columnconfigure(1, weight=0)
        panel.columnconfigure(2, weight=1)

        memory = self._card(panel, width=250, help_key="memory")
        memory.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self._metric_content(memory, "系统 / 程序内存", self.memory_var, self.memory_detail_var)

        gpu = self._card(panel, width=270, help_key="gpu")
        gpu.grid(row=0, column=1, sticky="nsew", padx=6)
        self._metric_content(gpu, "GPU 显存 / 负载", self.gpu_var, self.gpu_detail_var)

        context = self._card(panel, help_key="context")
        context.grid(row=0, column=2, sticky="nsew", padx=(6, 0))
        heading = tk.Frame(context, bg=c["PANEL_2"])
        heading.pack(fill="x", padx=12, pady=(6, 0))
        tk.Label(
            heading, textvariable=self.context_title_var, bg=c["PANEL_2"], fg=c["GOLD"],
            font=(self.font, 9, "bold"), anchor="w",
        ).pack(side="left", fill="x", expand=True)
        tk.Label(
            heading, textvariable=self.activity_var, bg=c["PANEL_2"], fg=c["GREEN"],
            font=(self.mono, 9), anchor="e",
        ).pack(side="right")
        self.context_label = tk.Label(
            context, textvariable=self.context_var, bg=c["PANEL_2"], fg=c["CREAM"],
            font=(self.font, 9), justify="left", anchor="nw", height=5,
        )
        self.context_label.pack(fill="both", expand=True, padx=12, pady=(3, 5))
        self.context_label.bind(
            "<Configure>",
            lambda event: self.context_label.configure(wraplength=max(180, event.width - 8)),
        )

    def _card(self, parent, width: int | None = None, help_key: str = ""):
        c = self.colors
        card = tk.Frame(
            parent, bg=c["PANEL_2"], height=116,
            highlightbackground=c["LINE"], highlightthickness=1,
        )
        if width:
            card.configure(width=width)
        card.pack_propagate(False)
        card._vr360_help_key = help_key
        return card

    def _metric_content(self, parent, title: str, value, detail) -> None:
        c = self.colors
        tk.Label(
            parent, text=title, bg=c["PANEL_2"], fg=c["MUTED"],
            font=(self.mono, 9), anchor="w",
        ).pack(fill="x", padx=12, pady=(7, 0))
        tk.Label(
            parent, textvariable=value, bg=c["PANEL_2"], fg=c["WARM_WHITE"],
            font=(self.mono, 11, "bold"), anchor="w",
        ).pack(fill="x", padx=12, pady=(2, 0))
        tk.Label(
            parent, textvariable=detail, bg=c["PANEL_2"], fg=c["DIM"],
            font=(self.font, 9), anchor="w",
        ).pack(fill="x", padx=12, pady=(2, 0))

    def start(self) -> None:
        self.monitor.start()
        self._tick()

    def attach_help(self) -> None:
        variable_help: dict[str, str] = {}
        for variables in (self.app.video_vars, self.app.photo_vars):
            for key, variable in variables.items():
                if key in HELP_BY_VARIABLE:
                    variable_help[str(variable)] = HELP_BY_VARIABLE[key]
        for widget in self._walk(self.root):
            text = self._widget_help(widget, variable_help)
            if text:
                widget._vr360_help_text = text
                widget.bind("<Enter>", lambda _event, value=text: self._show_help(value), add="+")
                widget.bind("<Leave>", self._schedule_pointer_help, add="+")
        self.app.notebook.bind("<<NotebookTabChanged>>", lambda _event: self._render_context(), add="+")

    def _walk(self, widget):
        yield widget
        for child in widget.winfo_children():
            yield from self._walk(child)

    def _widget_help(self, widget, variable_help: dict[str, str]) -> str | None:
        key = getattr(widget, "_vr360_help_key", "")
        if key:
            return self._special_help(key)
        if widget is getattr(self.app, "log_text", None):
            return SECTION_HELP["log"]
        if widget is getattr(self.app, "progress", None):
            return SECTION_HELP["progress"]
        if widget is getattr(self.app, "notebook", None):
            return guide(
                "切换视频合成与照片批处理页面。",
                "01 为双机视频；02 为照片目录批量配对。",
                "先在当前页面完成素材选择；顶部向导会随页面给出下一步。",
            )
        try:
            variable_name = str(widget.cget("textvariable"))
        except tk.TclError:
            variable_name = ""
        if variable_name in variable_help:
            return variable_help[variable_name]
        try:
            text = str(widget.cget("text"))
        except tk.TclError:
            text = ""
        if text in STATIC_HELP:
            return HELP_BY_VARIABLE[STATIC_HELP[text]]
        if text in ACTION_HELP:
            return ACTION_HELP[text]
        if text.startswith("浏览"):
            return guide(
                "通过文件选择器填写路径，避免手工输入错误。",
                "素材输入使用打开文件／目录；输出视频使用另存为。",
                "输出前确认目录和文件名，默认不覆盖已有文件。",
            )
        if "双机素材" in text or "照片目录" in text:
            return SECTION_HELP["sources"]
        if "左右目平视立体预览" in text:
            return SECTION_HELP["preview"]
        if "同步与立体校准" in text:
            return SECTION_HELP["calibration"]
        if "观察方向与双机遮挡" in text:
            return SECTION_HELP["spatial"]
        if "配对与立体校准" in text:
            return SECTION_HELP["pairing"]
        if text == "04  /  运行日志":
            return SECTION_HELP["log"]
        return getattr(widget.master, "_vr360_help_text", None)

    def _special_help(self, key: str) -> str:
        if key == "memory":
            return guide(
                "每 2 秒读取整机内存与本程序工作集。",
                "上行整机用量；下行程序占用与整机百分比。",
                "接近满载时关闭大型程序或降低光流宽度。",
            )
        if key == "gpu":
            return guide(
                "每 2 秒读取 NVIDIA 显存与负载。",
                "NVML 优先，nvidia-smi 兜底；不可用显示 N/A。",
                "显存不足可选 libx265；监控不影响合成。",
            )
        return guide(
            "悬停看作用／选项／推荐，空闲看状态。",
            "长任务轮播阶段、进度、用时与线程状态。",
            "悬停编码器、质量、同步等控件查看。",
        )

    def _show_help(self, text: str) -> None:
        self.hover_text = text
        self.context_title_var.set("功能说明 / 选项与推荐")
        self.context_var.set(text)

    def _schedule_pointer_help(self, _event=None) -> None:
        if not self.closed:
            self.root.after(40, self._read_pointer_help)

    def _read_pointer_help(self) -> None:
        if self.closed:
            return
        try:
            widget = self.root.winfo_containing(self.root.winfo_pointerx(), self.root.winfo_pointery())
        except tk.TclError:
            return
        text = None
        while widget is not None:
            text = getattr(widget, "_vr360_help_text", None)
            if text:
                break
            widget = getattr(widget, "master", None)
        self.hover_text = text
        self._render_context()

    def begin_task(self, kind: str) -> None:
        self.task_kind = kind
        self.task_state = "running"
        self.started_at = time.monotonic()
        self.finished_elapsed = None
        self.progress_value = 0.0
        self.estimator.reset()
        self.task_stage = {
            "analysis": "分析素材 · 时间同步与球面校准",
            "video": "准备影片 · 时间同步与球面校准",
            "photos": "照片批处理 · 配对与校准",
        }.get(kind, "正在处理")
        self._render_context(force=True)

    def set_stage(self, stage: str) -> None:
        self.task_stage = stage
        self._render_context(force=True)

    def note_log(self, message: str) -> None:
        self.last_log = message
        if self.task_state != "running":
            return
        if message.startswith("光流重投影："):
            self.task_stage = "光流重投影 · 逐帧中间视点合成"
        elif message.startswith("编码命令："):
            self.task_stage = "HEVC 编码 · 正在写入 8K Top-Bottom"

    def update_progress(self, value: float) -> None:
        self.progress_value = max(0.0, min(1.0, float(value)))
        self.estimator.update(self.progress_value)

    def request_cancel(self) -> None:
        if self.task_state == "running":
            self.task_state = "cancelling"
            self.task_stage = "正在取消 · 等待安全停止"
            self._render_context(force=True)

    def finish(self, success: bool) -> None:
        if self.started_at is not None:
            self.finished_elapsed = time.monotonic() - self.started_at
        self.task_state = "done" if success else "error"
        self.task_stage = "处理完成" if success else "处理失败 · 请查看日志"
        self._render_context(force=True)

    def _elapsed(self) -> float:
        if self.started_at is None:
            return 0.0
        if self.finished_elapsed is not None:
            return self.finished_elapsed
        return time.monotonic() - self.started_at

    def _remaining(self) -> float | None:
        return self.estimator.remaining()

    def _update_eta(self) -> None:
        if self.task_state in {"running", "cancelling"}:
            elapsed = format_hms(self._elapsed())
            if self.task_state == "cancelling":
                self.eta_var.set(f"正在安全停止 · 已运行 {elapsed}")
                return
            remaining = self._remaining()
            if remaining is None:
                label = "分析中" if self.task_kind == "analysis" else "准备／测速中"
                self.eta_var.set(f"{label} · 已运行 {elapsed}")
            else:
                self.eta_var.set(f"预计还需 {format_hms(remaining)}")
        elif self.task_state == "done":
            self.eta_var.set(f"已完成 · 总用时 {format_hms(self._elapsed())}")
        elif self.task_state == "error":
            self.eta_var.set(f"未完成 · 已运行 {format_hms(self._elapsed())}")
        else:
            self.eta_var.set("预计还需 —")

    def _selected_page(self) -> int:
        try:
            return int(self.app.notebook.index(self.app.notebook.select()))
        except (tk.TclError, ValueError):
            return 0

    def _idle_guidance(self) -> str:
        if self.task_state == "error":
            return "处理未完成。请查看下方日志末尾的错误；调整素材或设置后可重新尝试。"
        if self.task_state == "done":
            return "任务已完成。建议先在目标 VR 播放器中检查短片；确认无误后再输出完整影片。"
        if self._selected_page() == 1:
            photos = self.app.photo_vars
            if not photos["left"].get().strip() or not photos["right"].get().strip():
                return "下一步：分别选择左眼和右眼照片目录。默认按拍摄时间配对，最大时间差为 5 秒。"
            return "照片目录已就绪。下一步检查配对方式与输出目录，然后开始批量生成。"
        video = self.app.video_vars
        if not video["left"].get().strip() or not video["right"].get().strip():
            return "下一步：在 01 / 双机素材中选择左眼和右眼视频，再设置输出 MP4 路径。"
        if not video["output"].get().strip():
            return "左右素材已选择。下一步：设置输出 MP4 路径，建议保留足够磁盘空间。"
        if not self.app._plan_matches_sources():
            return "素材已选择。建议先点击“分析素材”检查同步与调平；也可直接生成，程序会自动完成分析。"
        if float(video["preview"].get() or 0) == 0:
            return "分析参数已就绪。建议先把预览秒数设为 3 检查效果，确认后改回 0 输出完整影片。"
        return "短片测试设置已就绪。点击“开始生成 3DVR”；完成后在目标 VR 播放器中检查同步与立体舒适度。"

    def _render_context(self, force: bool = False) -> None:
        second = int(time.monotonic())
        if not force and second == self.last_context_second:
            return
        self.last_context_second = second
        if self.hover_text is not None:
            return
        if self.task_state in {"running", "cancelling"}:
            elapsed = format_hms(self._elapsed())
            remaining = self._remaining()
            eta = "剩余时间估算中" if remaining is None else f"预计剩余 {format_hms(remaining)}"
            messages = [
                f"{self.task_stage} · 已运行 {elapsed}\n进度 {self.progress_value * 100:.1f}% · {eta}",
                f"我没有睡着，仍在工作 · 已运行 {elapsed}\n可继续查看日志、内存和显存。",
                f"界面响应正常 · {self.task_stage}\n8K／光流耗时较长属于正常。",
                f"资源每 2 秒刷新 · 已运行 {elapsed}\n停止请用“取消”，等待安全退出。",
            ]
            self.context_title_var.set("实时状态 / 正在运行")
            self.context_var.set(messages[(second // 6) % len(messages)])
            self.activity_var.set("◆ WORKING" if second % 2 else "● WORKING")
        else:
            self.context_title_var.set("智能向导 / 悬停查看建议")
            self.context_var.set(self._idle_guidance())
            self.activity_var.set("● READY" if self.task_state != "error" else "● CHECK")

    def _apply_resources(self) -> None:
        try:
            while True:
                kind, reading = self.resource_queue.get_nowait()
                if kind == "memory":
                    self._show_memory(reading)
                elif kind == "gpu":
                    self._show_gpu(reading)
        except queue.Empty:
            pass

    def _show_memory(self, reading: MemoryReading | None) -> None:
        if reading is None:
            self.memory_var.set("N/A · 未获取")
            self.memory_detail_var.set("系统内存监控暂不可用")
            return
        gib = 1024 ** 3
        self.memory_var.set(
            f"{reading.system_used_bytes / gib:.1f}/{reading.system_total_bytes / gib:.1f} GB"
        )
        self.memory_detail_var.set(
            f"程序 {reading.process_bytes / gib:.2f} GB · {reading.system_percent:.0f}%"
        )

    def _show_gpu(self, reading: GPUReading | None) -> None:
        if reading is None:
            self.gpu_var.set("N/A · 未获取")
            self.gpu_detail_var.set("无 NVIDIA 监控数据 · 不影响处理")
            return
        self.gpu_var.set(f"{reading.used_mib / 1024:.1f}/{reading.total_mib / 1024:.1f} GB")
        load = "N/A" if reading.utilization is None else f"{reading.utilization:.0f}%"
        devices = f" · {reading.device_count}卡" if reading.device_count > 1 else ""
        name = reading.name.replace("NVIDIA GeForce ", "").replace("NVIDIA ", "")
        name = name if len(name) <= 16 else name[:15] + "…"
        self.gpu_detail_var.set(f"{reading.index} · {load}{devices} · {name}")

    def _tick(self) -> None:
        if self.closed:
            return
        self._apply_resources()
        self._update_eta()
        self._render_context()
        try:
            self.root.after(250, self._tick)
        except tk.TclError:
            self.closed = True

    def close(self) -> None:
        self.closed = True
        self.monitor.close()
