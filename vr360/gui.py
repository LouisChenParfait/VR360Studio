from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk

from .gui_status import StatusCenter
from .pipeline import batch_photos, encode_video, make_video_plan, save_plan
from .preview import StereoPreview, format_timecode


def user_directory() -> Path:
    """Put frozen-app source/output defaults beside the executable, not in _internal."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent

# MIRA-derived warm-black / ember visual system.
BG = "#0A0705"
PANEL = "#121009"
PANEL_2 = "#1A130B"
WELL = "#080604"
CREAM = "#ECE1D4"
WARM_WHITE = "#FFF4E8"
MUTED = "#A08B74"
DIM = "#C9A184"
FAINT = "#6B5844"
EMBER = "#F36C00"
GOLD = "#FF9E45"
BLOOD = "#8E3416"
GREEN = "#A3BE8C"
LINE = "#35271C"
LINE_HI = "#7A3D13"
HEADER = BG
LOG_BG = "#080604"
LOG_FG = "#D8C9B8"
FONT = "Microsoft YaHei UI"
MONO = "Consolas"


class ScrollableFrame(tk.Frame):
    """A settings page that never pushes the fixed log panel off screen."""

    def __init__(self, parent) -> None:
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.frame = ttk.Frame(self.canvas, padding=(14, 12, 14, 18))
        self.window = self.canvas.create_window((0, 0), window=self.frame, anchor="nw")
        self.frame.bind("<Configure>", self._update_scroll_region)
        self.canvas.bind("<Configure>", self._resize_frame)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _update_scroll_region(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _resize_frame(self, event) -> None:
        self.canvas.itemconfigure(self.window, width=event.width)

    def _bind_wheel(self, _event=None) -> None:
        self.canvas.bind_all("<MouseWheel>", self._scroll)

    def _unbind_wheel(self, _event=None) -> None:
        self.canvas.unbind_all("<MouseWheel>")

    def _scroll(self, event) -> None:
        self.canvas.yview_scroll(int(-event.delta / 120), "units")


class CanvasProgress(tk.Canvas):
    """A DPI-safe progress bar with an explicit, always-visible ember fill."""

    def __init__(self, parent) -> None:
        super().__init__(parent, height=8, bg=PANEL_2, highlightthickness=0, borderwidth=0)
        self.value = 0.0
        self.bind("<Configure>", lambda _event: self._draw())

    def set(self, value: float) -> None:
        self.value = max(0.0, min(1.0, float(value)))
        self._draw()

    def __setitem__(self, key: str, value: float) -> None:
        if key == "value":
            self.set(value)

    def __getitem__(self, key: str) -> float:
        if key == "value":
            return self.value
        raise KeyError(key)

    def _draw(self) -> None:
        self.delete("all")
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        self.create_rectangle(0, 0, width, height, fill=PANEL_2, width=0)
        fill_width = round(width * self.value)
        if fill_width > 0:
            self.create_rectangle(0, 0, fill_width, height, fill=EMBER, width=0)
            self.create_rectangle(max(0, fill_width - 2), 0, fill_width, height, fill=GOLD, width=0)


class EyePane(tk.Frame):
    """One half of a seamless, centrally joined parallel-view stereo pair."""

    def __init__(self, parent, code: str, title: str, inner_side: str) -> None:
        super().__init__(parent, bg=WELL, highlightthickness=0, borderwidth=0)
        self.inner_side = inner_side
        heading = tk.Frame(self, bg=PANEL_2, height=30)
        heading.pack(fill="x")
        heading.pack_propagate(False)
        tk.Label(
            heading, text=f"{code}  /  {title}", bg=PANEL_2, fg=GOLD,
            font=(FONT, 9, "bold"), padx=10,
        ).pack(side="left", fill="y")
        tk.Label(
            heading, text="360° × 180°  等距柱状", bg=PANEL_2, fg=FAINT,
            font=(FONT, 8), padx=10,
        ).pack(side="right", fill="y")
        self.canvas = tk.Canvas(self, bg=WELL, height=180, highlightthickness=0, borderwidth=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self._draw())
        self.image = None
        self.photo = None
        self.message = "暂无画面"
        self._draw()

    def clear(self, message: str = "暂无画面") -> None:
        self.image = None
        self.photo = None
        self.message = message
        self._draw()

    def set_frame(self, frame) -> None:
        height, width = frame.shape[:2]
        if width > 960:
            frame = cv2.resize(frame, (960, max(1, round(height * 960 / width))), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        self.image = Image.fromarray(rgb)
        self.message = ""
        self._draw()

    def _draw(self) -> None:
        if not hasattr(self, "canvas"):
            return
        self.canvas.delete("all")
        width = max(80, self.canvas.winfo_width())
        height = max(80, self.canvas.winfo_height())
        if self.image is None:
            for x in range(0, width, 48):
                self.canvas.create_line(x, 0, x, height, fill="#17100A")
            for y in range(0, height, 48):
                self.canvas.create_line(0, y, width, y, fill="#17100A")
            self.canvas.create_text(
                width / 2, height / 2, text=self.message,
                fill=FAINT, font=(FONT, 10),
            )
            return
        image = self.image.copy()
        image.thumbnail((max(1, width), max(1, height)), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(image)
        # Left image grows to the right edge; right image grows from the left
        # edge. With zero inter-pane padding the two pictures meet at centre.
        if self.inner_side == "right":
            self.canvas.create_image(width, height // 2, image=self.photo, anchor="e")
        else:
            self.canvas.create_image(0, height // 2, image=self.photo, anchor="w")


class VR360StudioGUI:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("VR360 立体影像工作站 · 博飞文化")
        self.root.geometry("1280x960")
        self.root.minsize(1080, 760)
        self.queue = queue.Queue()
        self.worker = None
        self.cancel_event = threading.Event()
        self.plan = None
        self.video_vars = {}
        self.photo_vars = {}
        self.status_var = tk.StringVar(value="系统就绪 · 等待素材")
        self.percent_var = tk.StringVar(value="0.0%")
        self.preview_status_var = tk.StringVar(value="待机 · 尚未载入左右目")
        self.preview_time_var = tk.StringVar(value="00:00:00:00  /  00:00:00:00")
        self.preview_sync_var = tk.StringVar(value="平视立体 · 原始相对时间")
        self.preview_position = tk.DoubleVar(value=0.0)
        self.preview_playing = False
        self.preview_scrubbing = False
        self.preview_after = None
        self._updating_preview = False
        self.stereo_preview = StereoPreview()
        self.brand_logo = None
        self.brand_words = None
        self.status_center = StatusCenter(
            self,
            {
                "BG": BG, "PANEL_2": PANEL_2, "LINE": LINE, "GOLD": GOLD,
                "GREEN": GREEN, "CREAM": CREAM, "WARM_WHITE": WARM_WHITE,
                "MUTED": MUTED, "DIM": DIM,
            },
            (FONT, MONO),
        )
        self._configure_style()
        self._set_icon()
        self._build()
        self.status_center.attach_help()
        self.status_center.start()
        self.root.after(100, self._poll)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _configure_style(self) -> None:
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.root.configure(bg=BG)
        self.root.option_add("*Font", (FONT, 10))
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=CREAM, font=(FONT, 10))
        style.configure("Card.TLabel", background=PANEL, foreground=CREAM, font=(FONT, 10))
        style.configure("Hint.TLabel", background=BG, foreground=MUTED, font=(FONT, 9))
        style.configure("CardHint.TLabel", background=PANEL, foreground=MUTED, font=(FONT, 9))
        style.configure("Mono.TLabel", background=BG, foreground=DIM, font=(MONO, 9))
        style.configure("Section.TLabel", background=BG, foreground=GOLD, font=(MONO, 10, "bold"))
        style.configure(
            "TLabelframe", background=PANEL, bordercolor=LINE, borderwidth=1,
            relief="solid", padding=2,
        )
        style.configure(
            "TLabelframe.Label", background=BG, foreground=GOLD,
            font=(MONO, 9, "bold"), padding=(8, 3),
        )
        style.configure("TCheckbutton", background=BG, foreground=CREAM)
        style.configure("Card.TCheckbutton", background=PANEL, foreground=CREAM)
        style.map("TCheckbutton", background=[("active", BG)], foreground=[("active", GOLD)])
        style.map("Card.TCheckbutton", background=[("active", PANEL)], foreground=[("active", GOLD)])
        style.configure(
            "TEntry", fieldbackground=PANEL_2, foreground=WARM_WHITE, insertcolor=GOLD,
            bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=7,
        )
        style.map("TEntry", bordercolor=[("focus", EMBER)], fieldbackground=[("disabled", PANEL)])
        style.configure(
            "TCombobox", fieldbackground=PANEL_2, background=PANEL_2, foreground=CREAM,
            arrowcolor=GOLD, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=6,
        )
        style.map(
            "TCombobox", fieldbackground=[("readonly", PANEL_2)],
            foreground=[("readonly", CREAM)], bordercolor=[("focus", EMBER)],
        )
        style.configure(
            "TSpinbox", fieldbackground=PANEL_2, foreground=CREAM, insertcolor=GOLD,
            arrowcolor=GOLD, bordercolor=LINE, padding=5,
        )
        style.configure(
            "TButton", background=PANEL_2, foreground=DIM, bordercolor=LINE,
            lightcolor=LINE, darkcolor=LINE, padding=(13, 8), font=(MONO, 9),
        )
        style.map(
            "TButton", background=[("active", "#2B1B0D"), ("pressed", "#3A210E")],
            foreground=[("active", GOLD)], bordercolor=[("active", LINE_HI)],
        )
        style.configure(
            "Accent.TButton", background=EMBER, foreground=WARM_WHITE, bordercolor=EMBER,
            lightcolor=EMBER, darkcolor=EMBER, padding=(19, 10), font=(MONO, 10, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("active", GOLD), ("pressed", BLOOD), ("disabled", "#4A2A16")],
            foreground=[("active", BG), ("disabled", MUTED)],
            bordercolor=[("active", GOLD)],
        )
        style.configure(
            "Transport.TButton", background=WELL, foreground=DIM, bordercolor=LINE,
            padding=(10, 6), font=(MONO, 9),
        )
        style.map("Transport.TButton", background=[("active", PANEL_2)], foreground=[("active", GOLD)])
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 8))
        style.configure(
            "TNotebook.Tab", background=PANEL, foreground=MUTED, bordercolor=LINE,
            padding=(22, 10), font=(MONO, 10),
        )
        style.map(
            "TNotebook.Tab", background=[("selected", PANEL_2), ("active", PANEL_2)],
            foreground=[("selected", GOLD), ("active", CREAM)],
            bordercolor=[("selected", LINE_HI)],
        )
        style.configure(
            "Brand.Horizontal.TProgressbar", troughcolor=PANEL_2, background=EMBER,
            bordercolor=PANEL_2, lightcolor=EMBER, darkcolor=BLOOD, thickness=7,
        )
        style.configure(
            "TScrollbar", background=PANEL_2, troughcolor=BG, bordercolor=BG,
            arrowcolor=MUTED, darkcolor=PANEL_2, lightcolor=PANEL_2,
        )
        style.map("TScrollbar", background=[("active", BLOOD)])

    def _set_icon(self) -> None:
        icon = Path(__file__).resolve().parent.parent / "assets" / "app_icon.ico"
        if icon.is_file():
            try:
                self.root.iconbitmap(str(icon))
            except tk.TclError:
                pass

    def _brand_image(self, name: str, max_size: tuple[int, int]):
        path = Path(__file__).resolve().parent.parent / "assets" / name
        if not path.is_file():
            return None
        with Image.open(path) as source:
            image = source.convert("RGBA")
            image.thumbnail(max_size, Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(image)

    def _build(self) -> None:
        self._build_header()
        self._build_bottom()
        content = ttk.Frame(self.root, padding=(18, 6, 18, 6))
        content.pack(side="top", fill="both", expand=True)
        self.notebook = ttk.Notebook(content)
        self.notebook.pack(fill="both", expand=True)

        video_page = ttk.Frame(self.notebook)
        photos_page = ttk.Frame(self.notebook)
        for page in (video_page, photos_page):
            page.columnconfigure(0, weight=1)
            page.rowconfigure(0, weight=1)
        self.notebook.add(video_page, text="01  /  3DVR 视频")
        self.notebook.add(photos_page, text="02  /  照片批量配对")
        video = ScrollableFrame(video_page)
        video.grid(row=0, column=0, sticky="nsew")
        photos = ScrollableFrame(photos_page)
        photos.grid(row=0, column=0, sticky="nsew")
        self._build_video(video.frame)
        self._build_photos(photos.frame)
        self._build_video_actions(video_page)
        self._build_photo_actions(photos_page)

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=HEADER, highlightbackground=LINE_HI, highlightthickness=1)
        header.pack(side="top", fill="x")
        inner = tk.Frame(header, bg=HEADER)
        inner.pack(fill="x", padx=22, pady=(4, 0))

        self.header_spec = tk.Frame(inner, bg=HEADER)
        self.header_spec.pack(side="right", padx=(18, 0))
        tk.Label(
            self.header_spec, text="7680 × 3840", bg=HEADER, fg=WARM_WHITE,
            font=(MONO, 16, "bold"),
        ).pack(anchor="e")
        tk.Label(
            self.header_spec, text="8K  /  上左下右  /  3DVR", bg=HEADER, fg=EMBER,
            font=(FONT, 8),
        ).pack(anchor="e", pady=(2, 0))

        self.brand_logo = self._brand_image("brand_logo.png", (36, 48))
        if self.brand_logo:
            tk.Label(inner, image=self.brand_logo, bg=HEADER, borderwidth=0).pack(side="left")
        self.brand_words = self._brand_image("brand_words.png", (108, 32))
        if self.brand_words:
            tk.Label(inner, image=self.brand_words, bg=HEADER, borderwidth=0).pack(side="left", padx=(8, 14))
        tk.Frame(inner, bg=LINE_HI, width=1).pack(side="left", fill="y", pady=4)
        title = tk.Frame(inner, bg=HEADER)
        title.pack(side="left", fill="x", expand=True, padx=(14, 0))
        tk.Label(
            title, text="VR360 // 立体影像工作站", bg=HEADER, fg=WARM_WHITE,
            font=(FONT, 14, "bold"), anchor="w",
        ).pack(fill="x")
        inner.bind("<Configure>", self._fit_header)
        self.status_center.build(header)

    def _fit_header(self, event) -> None:
        visible = bool(self.header_spec.winfo_manager())
        if event.width < 1160 and visible:
            self.header_spec.pack_forget()
        elif event.width >= 1160 and not visible:
            self.header_spec.pack(side="right", padx=(18, 0))

    def _build_bottom(self) -> None:
        bottom = tk.Frame(self.root, bg=BG, highlightbackground=LINE, highlightthickness=1)
        bottom.pack(side="bottom", fill="x")

        title = tk.Frame(bottom, bg=BG)
        title.pack(fill="x", padx=18, pady=(8, 0))
        tk.Label(title, text="04  /  运行日志", bg=BG, fg=GOLD, font=(FONT, 9, "bold")).pack(side="left")
        self.cancel_button = ttk.Button(title, text="取消", command=self._cancel, state="disabled", style="Transport.TButton")
        self.cancel_button.pack(side="right", padx=(10, 0))
        tk.Label(title, textvariable=self.status_var, bg=BG, fg=EMBER, font=(FONT, 9)).pack(side="right")
        clear = tk.Button(
            title, text="清空", command=self._clear_log, bg=BG, fg=MUTED,
            activebackground=BG, activeforeground=GOLD, relief="flat", borderwidth=0,
            padx=8, pady=0, cursor="hand2", font=(FONT, 8),
        )
        clear.pack(side="right", padx=(0, 12))

        log_frame = tk.Frame(bottom, bg=LOG_BG, height=106, highlightbackground=LINE, highlightthickness=1)
        log_frame.pack(fill="x", padx=18, pady=(7, 7))
        log_frame.pack_propagate(False)
        self.log_text = tk.Text(
            log_frame, height=5, wrap="word", font=(MONO, 9), state="disabled",
            bg=LOG_BG, fg=LOG_FG, insertbackground=GOLD, selectbackground=BLOOD,
            relief="flat", borderwidth=0, padx=12, pady=9,
        )
        scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        progress_row = tk.Frame(bottom, bg=BG)
        progress_row.pack(fill="x", padx=18, pady=(0, 9))
        tk.Label(
            progress_row, textvariable=self.status_center.eta_var, bg=BG, fg=DIM,
            width=30, anchor="e", font=(MONO, 9),
        ).pack(side="right", padx=(12, 0))
        tk.Label(
            progress_row, textvariable=self.percent_var, bg=BG, fg=DIM,
            width=7, anchor="e", font=(MONO, 9),
        ).pack(side="right")
        self.progress = CanvasProgress(progress_row)
        self.progress.pack(side="left", fill="x", expand=True, pady=(7, 0))

    def _path_row(self, parent, row, label, key, variables, directory=False, save=False, default="", column=0):
        variables[key] = tk.StringVar(value=default)
        ttk.Label(parent, text=label, style="Card.TLabel").grid(row=row, column=column, sticky="w", pady=5)
        ttk.Entry(parent, textvariable=variables[key]).grid(row=row, column=column + 1, sticky="ew", padx=8, pady=5)

        def browse():
            if directory:
                value = filedialog.askdirectory(parent=self.root)
            elif save:
                value = filedialog.asksaveasfilename(parent=self.root, defaultextension=".mp4", filetypes=[("MP4", "*.mp4")])
            else:
                value = filedialog.askopenfilename(parent=self.root, filetypes=[("媒体文件", "*.mp4 *.mov *.jpg *.jpeg *.png *.insp"), ("全部", "*.*")])
            if value:
                variables[key].set(value)

        ttk.Button(parent, text="浏览 …", command=browse).grid(row=row, column=column + 2, pady=5, padx=(0, 8 if column == 0 else 0))

    def _spatial_options(self, parent, row, variables) -> None:
        variables["directional"] = tk.BooleanVar(value=True)
        variables["feather"] = tk.DoubleVar(value=16.0)
        frame = ttk.LabelFrame(parent, text="03.2  /  观察方向与双机遮挡", padding=12)
        frame.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        frame.columnconfigure(1, weight=1)
        ttk.Checkbutton(
            frame, text="前后向自动换眼，侧向平滑过渡（推荐）",
            variable=variables["directional"], style="Card.TCheckbutton",
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 5))
        self._path_row(frame, 1, "左机遮挡 PNG", "left_mask", variables)
        self._path_row(frame, 2, "右机遮挡 PNG", "right_mask", variables)
        ttk.Label(frame, text="遮罩羽化（像素）", style="Card.TLabel").grid(row=3, column=0, sticky="w", pady=5)
        ttk.Spinbox(frame, from_=0, to=128, increment=1, textvariable=variables["feather"], width=12).grid(row=3, column=1, sticky="w", padx=8, pady=5)
        ttk.Label(
            frame, text="白色＝用另一支相机替换，黑色＝保留；右眼遮罩自动跟随球面校正。",
            style="CardHint.TLabel",
        ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(3, 0))

    def _build_video(self, parent) -> None:
        parent.columnconfigure(1, weight=1)
        root = user_directory()
        source = ttk.LabelFrame(parent, text="01  /  双机素材", padding=12)
        source.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        source.columnconfigure(1, weight=1, uniform="source")
        source.columnconfigure(4, weight=1, uniform="source")
        self._path_row(source, 0, "左眼 / L", "left", self.video_vars)
        self._path_row(source, 0, "右眼 / R", "right", self.video_vars, column=3)
        self.video_vars["output"] = tk.StringVar(value=str(root / "VR360_TB_7680x3840.mp4"))
        self._build_preview(parent, 1)

        options = ttk.LabelFrame(parent, text="03.1  /  同步与立体校准", padding=12)
        options.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        for col in (1, 3, 5):
            options.columnconfigure(col, weight=1)
        self.video_vars["sync"] = tk.StringVar(value="auto")
        self.video_vars["convergence"] = tk.StringVar(value="0")
        self.video_vars["encoder"] = tk.StringVar(value="auto")
        self.video_vars["quality"] = tk.IntVar(value=18)
        self.video_vars["preview"] = tk.DoubleVar(value=0.0)
        self.video_vars["color"] = tk.BooleanVar(value=False)
        self.video_vars["align"] = tk.BooleanVar(value=True)
        self.video_vars["overwrite"] = tk.BooleanVar(value=False)
        self.video_vars["flow"] = tk.BooleanVar(value=False)
        self.video_vars["flow_width"] = tk.IntVar(value=960)
        ttk.Label(options, text="同步", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Combobox(options, textvariable=self.video_vars["sync"], values=["auto", "timecode", "audio", "onset"], state="readonly", width=12).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Label(options, text="立体窗 px / auto", style="Card.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Entry(options, textvariable=self.video_vars["convergence"], width=12).grid(row=0, column=3, sticky="ew", padx=6)
        ttk.Label(options, text="编码器", style="Card.TLabel").grid(row=0, column=4, sticky="w")
        ttk.Combobox(options, textvariable=self.video_vars["encoder"], values=["auto", "libx265", "hevc_nvenc", "hevc_qsv", "hevc_amf"], state="readonly", width=14).grid(row=0, column=5, sticky="ew", padx=6)
        ttk.Label(options, text="质量", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Spinbox(options, from_=12, to=30, textvariable=self.video_vars["quality"], width=12).grid(row=1, column=1, sticky="ew", padx=6, pady=(8, 0))
        ttk.Label(options, text="预览秒数（0=完整）", style="Card.TLabel").grid(row=1, column=2, sticky="w", pady=(8, 0))
        ttk.Entry(options, textvariable=self.video_vars["preview"], width=12).grid(row=1, column=3, sticky="ew", padx=6, pady=(8, 0))
        ttk.Checkbutton(options, text="右眼色彩匹配", variable=self.video_vars["color"], style="Card.TCheckbutton").grid(row=1, column=4, sticky="w", pady=(8, 0))
        ttk.Checkbutton(options, text="覆盖已有输出", variable=self.video_vars["overwrite"], style="Card.TCheckbutton").grid(row=1, column=5, sticky="w", pady=(8, 0))
        ttk.Checkbutton(options, text="左右画面球面对齐调平（yaw / pitch / roll）", variable=self.video_vars["align"], style="Card.TCheckbutton").grid(row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Checkbutton(
            options, text="斜侧光流重投影防重影（实验，较慢）",
            variable=self.video_vars["flow"], style="Card.TCheckbutton",
        ).grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Label(options, text="光流分析宽度", style="Card.TLabel").grid(row=3, column=4, sticky="w", pady=(8, 0))
        ttk.Spinbox(options, from_=240, to=1920, increment=240, textvariable=self.video_vars["flow_width"], width=12).grid(row=3, column=5, sticky="ew", padx=6, pady=(8, 0))
        self._spatial_options(parent, 3, self.video_vars)

    def _build_preview(self, parent, row: int) -> None:
        frame = ttk.LabelFrame(parent, text="02  /  左右目平视立体预览", padding=8)
        frame.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        status = tk.Frame(frame, bg=PANEL)
        status.pack(fill="x", pady=(0, 4))
        tk.Label(status, textvariable=self.preview_status_var, bg=PANEL, fg=MUTED, font=(MONO, 8)).pack(side="left")
        tk.Label(status, textvariable=self.preview_sync_var, bg=PANEL, fg=DIM, font=(FONT, 8)).pack(side="right")

        eyes = tk.Frame(frame, bg=WELL)
        eyes.pack(fill="x")
        eyes.columnconfigure(0, weight=1, uniform="eyes")
        eyes.columnconfigure(1, weight=1, uniform="eyes")
        self.left_eye = EyePane(eyes, "L", "左眼", inner_side="right")
        self.left_eye.grid(row=0, column=0, sticky="nsew")
        self.right_eye = EyePane(eyes, "R", "右眼", inner_side="left")
        self.right_eye.grid(row=0, column=1, sticky="nsew")

        transport = tk.Frame(frame, bg=PANEL)
        transport.pack(fill="x", pady=(4, 0))
        self.preview_load_button = ttk.Button(transport, text="↻  载入左右目", command=self._load_preview, style="Transport.TButton")
        self.preview_load_button.pack(side="right", padx=(8, 0))
        tk.Label(
            transport, textvariable=self.preview_time_var, bg=PANEL, fg=DIM,
            font=(MONO, 8), padx=6,
        ).pack(side="right")
        self.previous_button = ttk.Button(transport, text="上一帧", command=lambda: self._step_preview(-1), style="Transport.TButton")
        self.previous_button.pack(side="left")
        self.play_button = ttk.Button(transport, text="▶  播放", command=self._toggle_preview, style="Transport.TButton")
        self.play_button.pack(side="left", padx=5)
        self.next_button = ttk.Button(transport, text="下一帧", command=lambda: self._step_preview(1), style="Transport.TButton")
        self.next_button.pack(side="left", padx=(0, 6))
        self.preview_scale = tk.Scale(
            transport, variable=self.preview_position, from_=0.0, to=1.0, resolution=0.001,
            orient="horizontal", showvalue=False, bg=PANEL, fg=CREAM, troughcolor=PANEL_2,
            activebackground=GOLD, highlightthickness=0, borderwidth=0, sliderrelief="flat",
            sliderlength=16, length=160, command=self._scrub_preview,
        )
        self.preview_scale.pack(side="left", fill="x", expand=True)
        self.preview_scale.bind("<ButtonPress-1>", self._preview_scrub_start)
        self.preview_scale.bind("<ButtonRelease-1>", self._preview_scrub_end)

    def _build_video_actions(self, parent) -> None:
        actions = ttk.Frame(parent, padding=(2, 10, 2, 0))
        actions.grid(row=1, column=0, sticky="ew")
        self.video_button = ttk.Button(actions, text="开始生成 3DVR  →", style="Accent.TButton", command=self._encode_video)
        self.video_button.pack(side="right", padx=(8, 0))
        self.analyze_button = ttk.Button(actions, text="分析素材", command=self._analyze_video)
        self.analyze_button.pack(side="right", padx=(8, 0))
        ttk.Button(actions, text="浏览…", command=self._browse_output).pack(side="right")
        ttk.Label(actions, text="输出 MP4", style="TLabel").pack(side="left", padx=(0, 8))
        ttk.Entry(actions, textvariable=self.video_vars["output"], width=24).pack(side="left", fill="x", expand=True, padx=(0, 12))

    def _browse_output(self) -> None:
        current = Path(self.video_vars["output"].get())
        value = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".mp4", filetypes=[("MP4 视频", "*.mp4")],
            initialdir=str(current.parent) if current.parent.is_dir() else None,
            initialfile=current.name or "VR360_TB_7680x3840.mp4",
        )
        if value:
            self.video_vars["output"].set(value)

    def _build_photos(self, parent) -> None:
        parent.columnconfigure(1, weight=1)
        root = user_directory()
        source = ttk.LabelFrame(parent, text="01  /  照片目录", padding=12)
        source.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        source.columnconfigure(1, weight=1)
        self._path_row(source, 0, "左眼照片目录", "left", self.photo_vars, directory=True)
        self._path_row(source, 1, "右眼照片目录", "right", self.photo_vars, directory=True)
        self._path_row(source, 2, "输出目录", "output", self.photo_vars, directory=True, default=str(root / "photos_TB"))
        options = ttk.LabelFrame(parent, text="02  /  配对与立体校准", padding=12)
        options.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        self.photo_vars["pair"] = tk.StringVar(value="time")
        self.photo_vars["gap"] = tk.DoubleVar(value=5.0)
        self.photo_vars["convergence"] = tk.StringVar(value="0")
        self.photo_vars["color"] = tk.BooleanVar(value=False)
        self.photo_vars["align"] = tk.BooleanVar(value=True)
        self.photo_vars["each"] = tk.BooleanVar(value=False)
        self.photo_vars["overwrite"] = tk.BooleanVar(value=False)
        ttk.Label(options, text="配对方式", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Combobox(options, textvariable=self.photo_vars["pair"], values=["time", "name", "order"], state="readonly", width=12).grid(row=0, column=1, padx=6)
        ttk.Label(options, text="最大时间差（秒）", style="Card.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Entry(options, textvariable=self.photo_vars["gap"], width=10).grid(row=0, column=3, padx=6)
        ttk.Label(options, text="立体窗 px / auto", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(options, textvariable=self.photo_vars["convergence"], width=12).grid(row=1, column=1, padx=6, pady=(8, 0))
        ttk.Checkbutton(options, text="右眼色彩匹配", variable=self.photo_vars["color"], style="Card.TCheckbutton").grid(row=1, column=2, sticky="w", pady=(8, 0))
        ttk.Checkbutton(options, text="每对单独校准", variable=self.photo_vars["each"], style="Card.TCheckbutton").grid(row=1, column=3, sticky="w", pady=(8, 0))
        ttk.Checkbutton(options, text="球面对齐调平", variable=self.photo_vars["align"], style="Card.TCheckbutton").grid(row=2, column=1, sticky="w", pady=(8, 0))
        ttk.Checkbutton(options, text="覆盖已有输出", variable=self.photo_vars["overwrite"], style="Card.TCheckbutton").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self._spatial_options(parent, 2, self.photo_vars)
        ttk.Label(parent, text="支持 JPG / JPEG / PNG / TIFF / WebP / INSP；输出 7680×3840 上左下右 JPEG。", style="Hint.TLabel").grid(row=3, column=0, columnspan=3, sticky="w", pady=4)

    def _build_photo_actions(self, parent) -> None:
        actions = ttk.Frame(parent, padding=(2, 10, 2, 0))
        actions.grid(row=1, column=0, sticky="ew")
        ttk.Label(actions, text="照片批量 / 自动配对、校准并批量输出", style="Hint.TLabel").pack(side="left")
        self.photo_button = ttk.Button(actions, text="开始批量生成  →", style="Accent.TButton", command=self._run_photos)
        self.photo_button.pack(side="right")

    def _plan_matches_preview(self) -> bool:
        if self.plan is None or not self.stereo_preview.loaded:
            return False
        return (
            Path(self.stereo_preview.left_path) == Path(self.plan.left.path)
            and Path(self.stereo_preview.right_path) == Path(self.plan.right.path)
        )

    def _plan_matches_sources(self) -> bool:
        if self.plan is None:
            return False
        try:
            return (
                Path(self.video_vars["left"].get()).resolve() == Path(self.plan.left.path).resolve()
                and Path(self.video_vars["right"].get()).resolve() == Path(self.plan.right.path).resolve()
            )
        except (OSError, ValueError):
            return False

    def _load_preview(self) -> bool:
        self._pause_preview()
        left = self.video_vars["left"].get().strip()
        right = self.video_vars["right"].get().strip()
        if not left or not right:
            messagebox.showwarning("缺少素材", "请先选择左眼和右眼视频。", parent=self.root)
            return False
        if Path(left).resolve() == Path(right).resolve():
            messagebox.showwarning("素材重复", "左右眼不能选择同一个视频文件。", parent=self.root)
            return False
        self.preview_status_var.set("载入中 · 正在打开双路视频…")
        self.root.update_idletasks()
        try:
            use_plan = self._plan_matches_sources()
            left_start = self.plan.sync.left_start if use_plan else 0.0
            right_start = self.plan.sync.right_start if use_plan else 0.0
            duration = self.plan.sync.duration if use_plan else None
            frames = self.stereo_preview.open(left, right, left_start, right_start, duration)
            self.preview_scale.configure(to=max(0.001, self.stereo_preview.duration))
            self._show_preview_frames(frames)
            self._set_preview_position(0.0)
            mode = "同步预览" if use_plan else "原始画面"
            self.preview_sync_var.set(
                f"平视立体 · 同步 L {left_start:+.3f}s  R {right_start:+.3f}s" if use_plan else "平视立体 · 原始相对时间"
            )
            self.preview_status_var.set(
                f"{mode} · {self.stereo_preview.fps:.3f} 帧/秒 · {self.stereo_preview.left_size[0]}×{self.stereo_preview.left_size[1]}"
            )
            self._log(
                f"左右目平视立体预览已载入：{self.stereo_preview.duration:.3f}s，"
                f"{self.stereo_preview.fps:.3f} fps，模式={mode}。"
            )
            return True
        except Exception as exc:
            self.stereo_preview.close()
            self.left_eye.clear("预览错误")
            self.right_eye.clear("预览错误")
            self.preview_status_var.set("错误 · 预览载入失败")
            self._log("预览错误：" + str(exc))
            messagebox.showerror("无法载入预览", str(exc), parent=self.root)
            return False

    def _show_preview_frames(self, frames) -> None:
        self.left_eye.set_frame(frames[0])
        self.right_eye.set_frame(frames[1])

    def _set_preview_position(self, value: float) -> None:
        self._updating_preview = True
        self.preview_position.set(max(0.0, float(value)))
        self._updating_preview = False
        self.preview_time_var.set(
            f"{format_timecode(value, self.stereo_preview.fps)}  /  "
            f"{format_timecode(self.stereo_preview.duration, self.stereo_preview.fps)}"
        )

    def _seek_preview(self, value: float) -> None:
        if not self.stereo_preview.loaded:
            return
        try:
            frames = self.stereo_preview.seek(value)
            self._show_preview_frames(frames)
            self._set_preview_position(self.stereo_preview.position)
        except Exception as exc:
            self._pause_preview()
            self.preview_status_var.set("错误 · 无法读取当前画面")
            self._log("预览错误：" + str(exc))

    def _scrub_preview(self, value) -> None:
        if self._updating_preview:
            return
        seconds = float(value)
        self.preview_time_var.set(
            f"{format_timecode(seconds, self.stereo_preview.fps)}  /  "
            f"{format_timecode(self.stereo_preview.duration, self.stereo_preview.fps)}"
        )
        if self.stereo_preview.loaded and not self.preview_scrubbing:
            self._pause_preview()
            self._seek_preview(seconds)

    def _preview_scrub_start(self, _event=None) -> None:
        self.preview_scrubbing = True
        self._pause_preview()

    def _preview_scrub_end(self, _event=None) -> None:
        self.preview_scrubbing = False
        self._seek_preview(self.preview_position.get())

    def _step_preview(self, direction: int) -> None:
        if not self.stereo_preview.loaded and not self._load_preview():
            return
        self._pause_preview()
        self._seek_preview(self.stereo_preview.position + direction / self.stereo_preview.fps)

    def _toggle_preview(self) -> None:
        if self.preview_playing:
            self._pause_preview()
            return
        if not self.stereo_preview.loaded and not self._load_preview():
            return
        if self.stereo_preview.position >= self.stereo_preview.duration - 1 / self.stereo_preview.fps:
            self._seek_preview(0.0)
        self.preview_playing = True
        self.play_button.configure(text="❚❚  暂停")
        self.preview_status_var.set(f"正在播放 · {self.stereo_preview.fps:.3f} 帧/秒")
        self._preview_tick()

    def _preview_tick(self) -> None:
        if not self.preview_playing or not self.stereo_preview.loaded:
            return
        frame_step = max(1, round(self.stereo_preview.fps / 15))
        frames = self.stereo_preview.read(frame_step)
        if frames is None:
            self._pause_preview()
            self.preview_status_var.set("播放结束 · 已到达预览结尾")
            return
        self._show_preview_frames(frames)
        self._set_preview_position(self.stereo_preview.position)
        interval = max(20, round(1000 * frame_step / self.stereo_preview.fps))
        self.preview_after = self.root.after(interval, self._preview_tick)

    def _pause_preview(self) -> None:
        self.preview_playing = False
        if self.preview_after is not None:
            try:
                self.root.after_cancel(self.preview_after)
            except tk.TclError:
                pass
            self.preview_after = None
        if hasattr(self, "play_button"):
            self.play_button.configure(text="▶  播放")
        if self.stereo_preview.loaded and self.preview_status_var.get().startswith("正在播放"):
            self.preview_status_var.set("已暂停 · 可继续播放或拖动时间轴")

    def _apply_analysis_to_preview(self, plan) -> None:
        self.plan = plan
        if not self._plan_matches_preview():
            self.preview_sync_var.set("同步参数就绪 · 点击载入左右目")
            return
        self._pause_preview()
        try:
            frames = self.stereo_preview.apply_sync(
                plan.sync.left_start, plan.sync.right_start, plan.sync.duration,
            )
            self.preview_scale.configure(to=max(0.001, self.stereo_preview.duration))
            self._show_preview_frames(frames)
            self._set_preview_position(self.stereo_preview.position)
            self.preview_sync_var.set(
                f"平视立体 · 同步 L {plan.sync.left_start:+.3f}s  R {plan.sync.right_start:+.3f}s"
            )
            self.preview_status_var.set("同步预览 · 已应用素材分析的同步起点")
            self._log("左右目监看已切换到分析后的同步时间。")
        except Exception as exc:
            self._log("预览同步应用失败：" + str(exc))

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        for button in (self.analyze_button, self.video_button, self.photo_button, self.preview_load_button, self.play_button):
            button.configure(state=state)
        self.cancel_button.configure(state="normal" if busy else "disabled")

    def _start(self, target, kind: str) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("任务进行中", "请等待当前任务完成。", parent=self.root)
            return
        self._pause_preview()
        self.cancel_event.clear()
        self.progress["value"] = 0
        self.percent_var.set("0.0%")
        self.status_var.set("正在处理…")
        self.status_center.begin_task(kind)
        self._busy(True)
        self.worker = threading.Thread(target=target, daemon=True)
        self.worker.start()

    def _cancel(self) -> None:
        if self.worker and self.worker.is_alive():
            self.cancel_event.set()
            self.status_var.set("正在取消 · 正在安全停止")
            self.status_center.request_cancel()
            self._log("已请求取消，正在安全停止当前任务……")
            self.cancel_button.configure(state="disabled")

    def _video_plan(self):
        values = self.video_vars
        return make_video_plan(
            values["left"].get(), values["right"].get(), sync_mode=values["sync"].get(),
            convergence=values["convergence"].get(), color_match=values["color"].get(),
            align_level=values["align"].get(), directional_stereo=values["directional"].get(),
            left_occlusion=values["left_mask"].get().strip() or None,
            right_occlusion=values["right_mask"].get().strip() or None,
            occlusion_feather=values["feather"].get(),
            flow_transition=values["flow"].get(), flow_width=values["flow_width"].get(),
            log=lambda message: self.queue.put(("log", message)),
        )

    def _analyze_video(self) -> None:
        def task():
            try:
                self.queue.put(("stage", "分析素材 · 时间同步与球面校准"))
                plan = self._video_plan()
                self.queue.put(("stage", "分析素材 · 保存报告并更新同步预览"))
                output = Path(self.video_vars["output"].get()).resolve()
                save_plan(plan, output)
                self.queue.put(("analysis", plan))
                self.queue.put(("log", f"分析报告已保存：{output}.analysis.json"))
                self.queue.put(("done", "分析完成，左右目预览已采用同步起点；可检查日志后生成影片。"))
            except Exception as exc:
                self.queue.put(("error", str(exc)))
        self._start(task, "analysis")

    def _encode_video(self) -> None:
        def task():
            try:
                self.queue.put(("stage", "准备影片 · 时间同步与球面校准"))
                plan = self._video_plan()
                values = self.video_vars
                stage = "光流重投影 · 逐帧中间视点合成" if values["flow"].get() else "HEVC 编码 · 8K Top-Bottom 逐帧输出"
                self.queue.put(("stage", stage))
                output = encode_video(
                    plan, values["output"].get(), encoder=values["encoder"].get(),
                    quality=values["quality"].get(), preview_seconds=values["preview"].get(),
                    overwrite=values["overwrite"].get(),
                    log=lambda message: self.queue.put(("log", message)),
                    progress=lambda value: self.queue.put(("progress", value)),
                    cancel_event=self.cancel_event,
                )
                self.queue.put(("done", f"影片已生成：{output}"))
            except Exception as exc:
                self.queue.put(("error", str(exc)))
        self._start(task, "video")

    def _run_photos(self) -> None:
        def task():
            try:
                self.queue.put(("stage", "照片批处理 · 配对、校准与逐张输出"))
                v = self.photo_vars
                outputs = batch_photos(
                    v["left"].get(), v["right"].get(), v["output"].get(),
                    pair_by=v["pair"].get(), max_photo_gap=v["gap"].get(),
                    convergence=v["convergence"].get(), color_match=v["color"].get(),
                    align_level=v["align"].get(), directional_stereo=v["directional"].get(),
                    left_occlusion=v["left_mask"].get().strip() or None,
                    right_occlusion=v["right_mask"].get().strip() or None,
                    occlusion_feather=v["feather"].get(),
                    calibrate_each=v["each"].get(), overwrite=v["overwrite"].get(),
                    log=lambda message: self.queue.put(("log", message)),
                    progress=lambda value: self.queue.put(("progress", value)),
                )
                self.queue.put(("done", f"已生成 {len(outputs)} 张 TB 照片。"))
            except Exception as exc:
                self.queue.put(("error", str(exc)))
        self._start(task, "photos")

    def _poll(self) -> None:
        try:
            while True:
                kind, value = self.queue.get_nowait()
                if kind == "log":
                    self._log(value)
                    self.status_center.note_log(value)
                elif kind == "stage":
                    self.status_center.set_stage(value)
                elif kind == "progress":
                    value = max(0.0, min(1.0, float(value)))
                    self.progress["value"] = value
                    self.percent_var.set(f"{value * 100:.1f}%")
                    self.status_var.set("正在处理…")
                    self.status_center.update_progress(value)
                elif kind == "analysis":
                    self._apply_analysis_to_preview(value)
                elif kind == "done":
                    self._busy(False)
                    self.progress["value"] = 1
                    self.percent_var.set("100.0%")
                    self.status_var.set("处理完成")
                    self.status_center.update_progress(1.0)
                    self.status_center.finish(True)
                    self._log(value)
                    messagebox.showinfo("完成", value, parent=self.root)
                elif kind == "error":
                    self._busy(False)
                    self.status_var.set("错误 · 处理失败")
                    self.status_center.finish(False)
                    self._log("错误：" + value)
                    messagebox.showerror("处理失败", value, parent=self.root)
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _close(self) -> None:
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("任务进行中", "确定取消任务并退出吗？", parent=self.root):
                return
            self.cancel_event.set()
        self.status_center.close()
        self._pause_preview()
        self.stereo_preview.close()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def run_gui() -> None:
    VR360StudioGUI().run()
