"""Lightweight resource monitoring and progress estimation for the GUI.

No optional Python package is required. NVIDIA metrics come from the vendor's
own nvidia-smi utility; unsupported GPUs are reported as unavailable rather
than displaying a fabricated value.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time


@dataclass(frozen=True)
class MemoryReading:
    process_bytes: int
    system_used_bytes: int
    system_total_bytes: int

    @property
    def system_percent(self) -> float:
        if not self.system_total_bytes:
            return 0.0
        return 100.0 * self.system_used_bytes / self.system_total_bytes


@dataclass(frozen=True)
class GPUReading:
    index: int
    name: str
    used_mib: float
    total_mib: float
    utilization: float | None
    device_count: int = 1


def windows_memory_reading() -> MemoryReading | None:
    """Read process RSS and physical system memory using the Windows API."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class MemoryStatusEx(ctypes.Structure):
            _fields_ = [
                ("length", wintypes.DWORD),
                ("memory_load", wintypes.DWORD),
                ("total_physical", ctypes.c_ulonglong),
                ("available_physical", ctypes.c_ulonglong),
                ("total_page_file", ctypes.c_ulonglong),
                ("available_page_file", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong),
                ("available_virtual", ctypes.c_ulonglong),
                ("available_extended_virtual", ctypes.c_ulonglong),
            ]

        class ProcessMemoryCountersEx(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("page_fault_count", wintypes.DWORD),
                ("peak_working_set_size", ctypes.c_size_t),
                ("working_set_size", ctypes.c_size_t),
                ("quota_peak_paged_pool_usage", ctypes.c_size_t),
                ("quota_paged_pool_usage", ctypes.c_size_t),
                ("quota_peak_non_paged_pool_usage", ctypes.c_size_t),
                ("quota_non_paged_pool_usage", ctypes.c_size_t),
                ("pagefile_usage", ctypes.c_size_t),
                ("peak_pagefile_usage", ctypes.c_size_t),
                ("private_usage", ctypes.c_size_t),
            ]

        status = MemoryStatusEx()
        status.length = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None

        counters = ProcessMemoryCountersEx()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        process = kernel32.GetCurrentProcess()
        psapi = ctypes.windll.psapi
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCountersEx), wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        if not psapi.GetProcessMemoryInfo(
            process, ctypes.byref(counters), ctypes.sizeof(counters),
        ):
            return None
        return MemoryReading(
            process_bytes=int(counters.working_set_size),
            system_used_bytes=int(status.total_physical - status.available_physical),
            system_total_bytes=int(status.total_physical),
        )
    except (AttributeError, OSError, TypeError, ValueError):
        return None


def find_nvidia_smi() -> str | None:
    executable = shutil.which("nvidia-smi")
    if executable:
        return executable
    if sys.platform == "win32":
        candidates = [
            Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "NVIDIA Corporation" / "NVSMI" / "nvidia-smi.exe",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
    return None


def parse_nvidia_smi(text: str) -> list[GPUReading]:
    readings: list[GPUReading] = []
    for line in text.splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) != 5:
            continue
        try:
            index = int(fields[0])
            used = float(fields[2])
            total = float(fields[3])
            utilization = None if fields[4] in {"N/A", "[N/A]", ""} else float(fields[4])
        except ValueError:
            continue
        readings.append(GPUReading(index, fields[1], used, total, utilization))
    return readings


def nvml_gpu_reading() -> GPUReading | None:
    """Read NVIDIA metrics directly from the driver's NVML library."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        class NvmlMemory(ctypes.Structure):
            _fields_ = [
                ("total", ctypes.c_ulonglong),
                ("free", ctypes.c_ulonglong),
                ("used", ctypes.c_ulonglong),
            ]

        class NvmlUtilization(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        library = ctypes.CDLL("nvml.dll")
        initialized = False
        try:
            if library.nvmlInit_v2() != 0:
                return None
            initialized = True
            count = ctypes.c_uint()
            if library.nvmlDeviceGetCount_v2(ctypes.byref(count)) != 0:
                return None
            readings: list[GPUReading] = []
            for index in range(count.value):
                handle = ctypes.c_void_p()
                if library.nvmlDeviceGetHandleByIndex_v2(index, ctypes.byref(handle)) != 0:
                    continue
                memory = NvmlMemory()
                if library.nvmlDeviceGetMemoryInfo(handle, ctypes.byref(memory)) != 0:
                    continue
                utilization = NvmlUtilization()
                load = None
                if library.nvmlDeviceGetUtilizationRates(handle, ctypes.byref(utilization)) == 0:
                    load = float(utilization.gpu)
                name_buffer = ctypes.create_string_buffer(96)
                if library.nvmlDeviceGetName(handle, name_buffer, len(name_buffer)) == 0:
                    name = name_buffer.value.decode("utf-8", errors="replace")
                else:
                    name = "NVIDIA GPU"
                readings.append(GPUReading(
                    index, name, memory.used / 1024 ** 2, memory.total / 1024 ** 2,
                    load, int(count.value),
                ))
            if not readings:
                return None
            return max(readings, key=lambda item: item.used_mib)
        finally:
            if initialized:
                library.nvmlShutdown()
    except (AttributeError, OSError, TypeError, ValueError):
        return None


def nvidia_smi_reading() -> GPUReading | None:
    executable = find_nvidia_smi()
    if not executable:
        return None
    command = [
        executable,
        "--query-gpu=index,name,memory.used,memory.total,utilization.gpu",
        "--format=csv,noheader,nounits",
    ]
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=3, creationflags=flags, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    readings = parse_nvidia_smi(result.stdout)
    if not readings:
        return None
    selected = max(readings, key=lambda item: item.used_mib)
    return GPUReading(
        selected.index, selected.name, selected.used_mib, selected.total_mib,
        selected.utilization, len(readings),
    )


def nvidia_gpu_reading() -> GPUReading | None:
    return nvml_gpu_reading() or nvidia_smi_reading()


class ResourceMonitor:
    """Collect metrics away from Tk's UI thread and publish them to a queue."""

    def __init__(self, output: queue.Queue, interval: float = 2.0) -> None:
        self.output = output
        self.interval = interval
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(
            target=self._run, name="VR360 resource monitor", daemon=True,
        )
        self.thread.start()

    def _run(self) -> None:
        while not self.stop_event.is_set():
            self.output.put(("memory", windows_memory_reading()))
            self.output.put(("gpu", nvidia_gpu_reading()))
            self.stop_event.wait(self.interval)

    def close(self) -> None:
        self.stop_event.set()


class ProgressEstimator:
    """Estimate remaining time from observed progress, excluding preparation."""

    def __init__(self, window_seconds: float = 180.0) -> None:
        self.window_seconds = window_seconds
        self.samples: deque[tuple[float, float]] = deque()

    def reset(self) -> None:
        self.samples.clear()

    def update(self, value: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        value = max(0.0, min(1.0, float(value)))
        if self.samples and value + 1e-9 < self.samples[-1][1]:
            self.reset()
        self.samples.append((now, value))
        while len(self.samples) > 2 and now - self.samples[0][0] > self.window_seconds:
            self.samples.popleft()

    def remaining(self, now: float | None = None) -> float | None:
        now = time.monotonic() if now is None else now
        if not self.samples:
            return None
        latest_time, latest_value = self.samples[-1]
        if latest_value >= 1.0:
            return 0.0
        if len(self.samples) < 3:
            return None
        start_time, start_value = self.samples[0]
        elapsed = latest_time - start_time
        delta = latest_value - start_value
        if elapsed < 2.0 or delta <= 0.0:
            return None
        rate = delta / elapsed
        if rate <= 0.0:
            return None
        return max(0.0, (1.0 - latest_value) / rate)


def format_hms(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    total = max(0, int(seconds + 0.5))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"
