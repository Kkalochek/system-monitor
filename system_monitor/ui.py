from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import ttk

import psutil

from system_monitor.metrics import Monitor, Snapshot, format_bytes


BACKGROUND = "#f3f6f4"
SURFACE = "#ffffff"
INK = "#172c2c"
MUTED = "#496461"
TEAL = "#176b59"
BLUE = "#315c94"
FONT = "Helvetica"


class MonitorWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("System Monitor")
        self.root.geometry("820x400")
        self.root.minsize(760, 330)
        self.root.configure(background=BACKGROUND)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="monitor")
        self.monitor: Monitor | None = None
        self.snapshot: Snapshot | None = None
        self.sample_job = None
        self.sample_timer = None
        self.disk_value = tk.DoubleVar(value=0)

        self.interval = tk.StringVar(value="2")
        self.computer = tk.StringVar(value="Получение сведений о компьютере…")
        self.cpu = tk.StringVar(value="—")
        self.cpu_info = tk.StringVar(value="Получение сведений о процессоре…")
        self.memory = tk.StringVar(value="—")
        self.memory_info = tk.StringVar(value="Получение сведений о памяти…")
        self.disk = tk.StringVar()
        self.disk_info = tk.StringVar(value="Получение сведений о накопителях…")
        self.status = tk.StringVar(value="Ожидание первого замера")

        self.build()
        self.start_sample()

    def build(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TButton", padding=(10, 7))
        style.configure("TCombobox", padding=4)
        style.configure(
            "Disk.Horizontal.TProgressbar",
            troughcolor="#e5eee9",
            background=TEAL,
            lightcolor=TEAL,
            darkcolor=TEAL,
            bordercolor="#e5eee9",
            thickness=12,
        )
        page = tk.Frame(self.root, background=BACKGROUND, padx=24, pady=20)
        page.pack(fill="both", expand=True)
        page.columnconfigure((0, 1), weight=1, uniform="half")

        header = tk.Frame(page, background=BACKGROUND)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        tk.Label(
            header, text="System Monitor", background=BACKGROUND, foreground=INK,
            font=(FONT, 26, "bold"), anchor="w",
        ).pack(anchor="w")
        tk.Label(
            header, textvariable=self.computer, background=BACKGROUND, foreground=MUTED,
            font=(FONT, 11), anchor="w",
        ).pack(anchor="w")

        toolbar = tk.Frame(header, background=BACKGROUND)
        toolbar.place(relx=1, rely=0.4, anchor="e")
        tk.Label(
            toolbar, text="Обновление, с", background=BACKGROUND, foreground=MUTED,
            font=(FONT, 10),
        ).pack(side="left", padx=(0, 6))
        picker = ttk.Combobox(
            toolbar, textvariable=self.interval, values=("1", "2", "5", "10"),
            state="readonly", width=3,
        )
        picker.pack(side="left")
        picker.bind("<<ComboboxSelected>>", self.change_interval)
        self.metric_card(page, 0, "Загрузка процессора", self.cpu, self.cpu_info, TEAL)
        self.metric_card(page, 1, "Использование памяти", self.memory, self.memory_info, BLUE)

        storage = tk.Frame(page, background=SURFACE, padx=18, pady=12)
        storage.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        storage.columnconfigure(1, weight=1)
        tk.Label(
            storage, text="Накопитель", background=SURFACE, foreground=INK,
            font=(FONT, 11, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.disk_picker = ttk.Combobox(storage, textvariable=self.disk, state="disabled", width=28)
        self.disk_picker.grid(row=0, column=1, sticky="w")
        self.disk_picker.bind("<<ComboboxSelected>>", self.update_disk)
        tk.Label(
            storage, textvariable=self.disk_info, background=SURFACE, foreground=MUTED,
            font=(FONT, 10), anchor="e",
        ).grid(row=0, column=2, sticky="e")
        ttk.Progressbar(
            storage, style="Disk.Horizontal.TProgressbar", variable=self.disk_value, maximum=100,
        ).grid(row=1, column=0, columnspan=3, sticky="ew", pady=(9, 0))

        footer = tk.Frame(page, background=BACKGROUND)
        footer.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(9, 0))
        tk.Label(
            footer, textvariable=self.status, background=BACKGROUND, foreground=MUTED,
            font=(FONT, 10), anchor="w",
        ).pack(fill="x")

    def metric_card(self, page, column, title, value, detail, color):
        card = tk.Frame(page, background=SURFACE, padx=18, pady=10)
        margin = (0, 6) if column == 0 else (6, 0)
        card.grid(row=1, column=column, sticky="nsew", padx=margin)
        tk.Label(
            card, text=title, background=SURFACE, foreground=INK, font=(FONT, 11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card, textvariable=value, background=SURFACE, foreground=color,
            font=(FONT, 24, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card, textvariable=detail, background=SURFACE, foreground=MUTED,
            font=(FONT, 10), anchor="w", justify="left", wraplength=315,
        ).pack(anchor="w")

    def collect(self):
        if self.monitor is None:
            self.monitor = Monitor()
        return self.monitor.collect()

    def start_sample(self):
        self.sample_timer = None
        self.sample_job = self.executor.submit(self.collect)
        self.poll_sample()

    def poll_sample(self):
        if not self.sample_job.done():
            self.root.after(50, self.poll_sample)
            return
        try:
            self.update_sample(self.sample_job.result())
        except (OSError, psutil.Error) as error:
            self.status.set(f"Ошибка получения показателей. {error}")
        self.sample_job = None
        self.sample_timer = self.root.after(int(self.interval.get()) * 1000, self.start_sample)

    def change_interval(self, _event):
        if self.sample_timer is not None:
            self.root.after_cancel(self.sample_timer)
            self.start_sample()

    def update_sample(self, snapshot: Snapshot):
        self.snapshot = snapshot
        self.computer.set(f"{snapshot.computer}  ·  {snapshot.os_name}")
        self.cpu.set(f"{snapshot.cpu_percent:.1f} %")
        self.cpu_info.set(
            f"{snapshot.cpu_model or 'Модель недоступна'}\n"
            f"Физические ядра — {snapshot.physical_cores or 'недоступно'}"
            f"  ·  Логические — {snapshot.logical_cores or 'недоступно'}"
        )
        self.memory.set(f"{snapshot.memory_percent:.1f} %")
        self.memory_info.set(
            f"Занято {format_bytes(snapshot.memory_used)} из {format_bytes(snapshot.memory_total)}"
            f"\nДоступно {format_bytes(snapshot.memory_available)}"
        )
        self.status.set(f"Последнее обновление в {snapshot.collected_at:%H:%M:%S}")
        mounts = tuple(disk.mount for disk in snapshot.disks)
        if self.disk_picker["values"] != mounts:
            self.disk_picker.configure(values=mounts, state="readonly" if mounts else "disabled")
        if self.disk.get() not in mounts:
            self.disk.set(mounts[0] if mounts else "")
        self.update_disk()

    def update_disk(self, _event=None):
        disk = next((disk for disk in self.snapshot.disks if disk.mount == self.disk.get()), None)
        if disk is None:
            self.disk_info.set("Сведения о накопителях недоступны")
            self.disk_value.set(0)
        else:
            self.disk_info.set(
                f"{disk.percent:.1f} %  ·  Занято {format_bytes(disk.used)}"
                f" из {format_bytes(disk.total)}\nСвободно {format_bytes(disk.free)}"
            )
            self.disk_value.set(disk.percent)

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()
