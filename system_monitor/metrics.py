from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import os
import platform
import socket
import subprocess
from time import monotonic

import psutil


@dataclass(frozen=True)
class Disk:
    mount: str
    device: str
    total: int
    used: int
    free: int
    percent: float


@dataclass(frozen=True)
class Snapshot:
    collected_at: datetime
    computer: str
    os_name: str
    cpu_model: str | None
    logical_cores: int | None
    physical_cores: int | None
    cpu_percent: float
    memory_total: int
    memory_used: int
    memory_available: int
    memory_percent: float
    disks: tuple[Disk, ...]


@dataclass(frozen=True)
class Process:
    pid: int
    name: str
    memory: int | None


def format_bytes(value: int | None) -> str:
    if value is None:
        return "Недоступно"
    size = float(value)
    for unit in ("Б", "КиБ", "МиБ", "ГиБ", "ТиБ"):
        if size < 1024 or unit == "ТиБ":
            return f"{size:.0f} {unit}" if unit == "Б" else f"{size:.1f} {unit}"
        size /= 1024
    raise AssertionError("Неизвестная единица размера")


def get_cpu_model() -> str | None:
    system = platform.system()
    if system == "Darwin":
        try:
            result = subprocess.run(
                ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                check=True,
                timeout=2,
            )
            return result.stdout.strip() or None
        except (OSError, subprocess.SubprocessError):
            return None
    if system == "Linux":
        try:
            for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
                key, _, value = line.partition(":")
                if key.strip() in {"model name", "Hardware"} and value.strip():
                    return value.strip()
        except OSError:
            return None
    if system == "Windows":
        import winreg

        try:
            key_path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                model, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            return model.strip() or None
        except OSError:
            return None
    return platform.processor().strip() or None


def get_disks() -> tuple[Disk, ...]:
    partitions = {item.mountpoint: item.device for item in psutil.disk_partitions()}
    root = Path.home().anchor or os.sep
    partitions.setdefault(root, root)
    disks = []
    for mount, device in sorted(partitions.items()):
        try:
            usage = psutil.disk_usage(mount)
        except OSError:
            continue
        disks.append(Disk(mount, device, usage.total, usage.used, usage.free, usage.percent))
    return tuple(disks)


class Monitor:
    def __init__(self):
        self.computer = socket.gethostname()
        mac_version = platform.mac_ver()[0]
        self.os_name = f"macOS {mac_version}" if mac_version else f"{platform.system()} {platform.release()}"
        self.cpu_model = get_cpu_model()
        self.logical_cores = psutil.cpu_count()
        self.physical_cores = psutil.cpu_count(logical=False)
        self.disks: tuple[Disk, ...] = ()
        self.disks_updated_at = float("-inf")

    def collect(self, *, refresh_disks: bool = False) -> Snapshot:
        # Для измерения загрузки ЦП сравниваем два замера в фоновом потоке.
        cpu_percent = psutil.cpu_percent(interval=0.15)
        memory = psutil.virtual_memory()
        if refresh_disks or monotonic() - self.disks_updated_at >= 5:
            try:
                self.disks = get_disks()
            except (OSError, psutil.Error):
                self.disks = ()
            self.disks_updated_at = monotonic()
        return Snapshot(
            collected_at=datetime.now().astimezone(),
            computer=self.computer,
            os_name=self.os_name,
            cpu_model=self.cpu_model,
            logical_cores=self.logical_cores,
            physical_cores=self.physical_cores,
            cpu_percent=cpu_percent,
            memory_total=memory.total,
            memory_used=memory.total - memory.available,
            memory_available=memory.available,
            memory_percent=memory.percent,
            disks=self.disks,
        )


def get_processes() -> list[Process]:
    processes = []
    for process in psutil.process_iter(["pid", "name", "memory_info"]):
        info = process.info
        memory = info["memory_info"]
        processes.append(Process(info["pid"], info["name"] or "Недоступно", memory.rss if memory else None))
    return sorted(processes, key=lambda process: process.pid)
