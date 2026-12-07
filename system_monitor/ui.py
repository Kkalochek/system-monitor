from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path
import sqlite3
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import psutil

from system_monitor.api import StatusServer, local_addresses, status_payload
from system_monitor.file_browser import FileBrowser
from system_monitor.history_browser import HistoryBrowser
from system_monitor.metrics import Monitor, Snapshot, format_bytes, get_processes
from system_monitor.process_browser import ProcessBrowser
from system_monitor.report import save_report
from system_monitor.storage import Database, Settings


BACKGROUND = "#f3f6f4"
SURFACE = "#ffffff"
INK = "#172c2c"
MUTED = "#496461"
LINE = "#dce7e1"
TEAL = "#176b59"
BLUE = "#315c94"
NAVY = "#172f46"
FONT = "Helvetica"


class UsageChart(tk.Canvas):
    def __init__(self, parent, title: str, color: str):
        super().__init__(parent, background=SURFACE, height=200, width=300, highlightthickness=0)
        self.title = title
        self.color = color
        self.points: deque[tuple[datetime, float]] = deque(maxlen=60)
        self.bind("<Configure>", self.draw)

    def add_point(self, time: datetime, percent: float):
        self.points.append((time, percent))
        self.draw()

    def draw(self, _event=None):
        self.delete("all")
        left, top = 46, 49
        right, bottom = self.winfo_width() - 22, self.winfo_height() - 30
        if right <= left or bottom <= top:
            return
        self.create_text(18, 22, anchor="w", text=self.title, fill=INK, font=(FONT, 11, "bold"))
        for percent in (0, 50, 100):
            y = bottom - (bottom - top) * percent / 100
            self.create_line(left, y, right, y, fill=LINE)
            self.create_text(
                left - 7, y, anchor="e", text=f"{percent}%", fill=MUTED, font=(FONT, 9),
            )
        if not self.points:
            return
        first_time = self.points[0][0]
        last_time = self.points[-1][0]
        duration = max((last_time - first_time).total_seconds(), 1)
        coordinates = []
        for time, percent in self.points:
            x = left + (right - left) * (time - first_time).total_seconds() / duration
            y = bottom - (bottom - top) * percent / 100
            coordinates.extend((x, y))
        if len(coordinates) >= 4:
            self.create_line(*coordinates, width=2.5, fill=self.color)
        x, y = coordinates[-2:]
        self.create_oval(x - 3, y - 3, x + 3, y + 3, fill=self.color, outline="")
        self.create_text(
            left, bottom + 13, anchor="w", text=first_time.strftime("%H:%M:%S"),
            fill=MUTED, font=(FONT, 9),
        )
        if first_time != last_time:
            self.create_text(
                right, bottom + 13, anchor="e", text=last_time.strftime("%H:%M:%S"),
                fill=MUTED, font=(FONT, 9),
            )


class MonitorWindow:
    def __init__(self, root: tk.Tk, database: Database | None = None):
        self.root = root
        self.root.title("System Monitor")
        self.root.geometry("1080x700")
        self.root.minsize(930, 615)
        self.root.configure(background=BACKGROUND)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="monitor")
        self.database = database
        self.settings = Settings()
        self.storage_error = ""
        if database is not None:
            try:
                self.settings = database.load_settings()
            except (OSError, sqlite3.Error) as error:
                self.storage_error = f"Не удалось прочитать настройки. {error}"
        self.history_browser = None
        self.last_saved = float("-inf")
        self.monitor: Monitor | None = None
        self.snapshot: Snapshot | None = None
        self.api_payload: dict | None = None
        self.api_server: StatusServer | None = None
        self.sample_job = None
        self.report_job = None
        self.sample_timer = None
        self.disk_animation = None
        self.disk_target = 0.0
        self.disk_value = tk.DoubleVar(value=0)

        self.interval = tk.StringVar(value=str(self.settings.refresh_seconds))
        self.computer = tk.StringVar(value="Получение сведений о компьютере…")
        self.cpu = tk.StringVar(value="—")
        self.cpu_info = tk.StringVar(value="Получение сведений о процессоре…")
        self.memory = tk.StringVar(value="—")
        self.memory_info = tk.StringVar(value="Получение сведений о памяти…")
        self.disk = tk.StringVar()
        self.disk_info = tk.StringVar(value="Получение сведений о накопителях…")
        self.status = tk.StringVar(value="Ожидание первого замера")
        self.report_status = tk.StringVar()

        self.build()
        if self.settings.workspace is not None and self.settings.workspace.is_dir():
            self.file_browser.set_workspace(self.settings.workspace)
        self.start_sample()
        self.configure_api()

    def build(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TButton", padding=(10, 7))
        style.configure("TCombobox", padding=4)
        style.layout("Pages.TNotebook.Tab", [])
        style.configure("Pages.TNotebook", borderwidth=0)
        style.configure(
            "Navigation.TButton", background=NAVY, foreground="#e5eef4", borderwidth=0,
            anchor="w", padding=(11, 11),
        )
        style.map("Navigation.TButton", background=[("active", "#26465c")])
        style.configure(
            "Current.Navigation.TButton", background=TEAL, foreground="#ffffff",
        )
        style.map("Current.Navigation.TButton", background=[("active", "#215f55")])
        style.configure("Treeview", rowheight=27, background=SURFACE, fieldbackground=SURFACE, foreground=INK)
        style.map("Treeview", background=[("selected", "#d2ece8")], foreground=[("selected", INK)])
        style.configure(
            "Disk.Horizontal.TProgressbar",
            troughcolor="#e5eee9",
            background=TEAL,
            lightcolor=TEAL,
            darkcolor=TEAL,
            bordercolor="#e5eee9",
            thickness=12,
        )
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        notebook = ttk.Notebook(self.root, style="Pages.TNotebook")
        notebook.grid(row=0, column=1, sticky="nsew")
        self.notebook = notebook
        page = tk.Frame(notebook, background=BACKGROUND, padx=24, pady=18)
        notebook.add(page, text="Мониторинг")
        self.file_browser = FileBrowser(notebook, self.save_workspace, self.record_event)
        notebook.add(self.file_browser, text="Файлы")
        self.process_browser = ProcessBrowser(notebook, self.record_event)
        notebook.add(self.process_browser, text="Процессы")
        if self.database is not None:
            self.history_browser = HistoryBrowser(notebook, self.database, self.settings, self.apply_settings)
            notebook.add(self.history_browser, text="История и настройки")
        self.build_navigation(notebook)
        notebook.bind("<<NotebookTabChanged>>", self.update_active_tab)
        page.columnconfigure((0, 1), weight=1, uniform="half")
        page.rowconfigure(2, weight=1)

        header = tk.Frame(page, background=BACKGROUND)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        header.columnconfigure(0, weight=1)
        tk.Label(
            header, text="Мониторинг системы", background=BACKGROUND, foreground=INK,
            font=(FONT, 26, "bold"), anchor="w",
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            header, textvariable=self.computer, background=BACKGROUND, foreground=MUTED,
            font=(FONT, 11), anchor="w",
        ).grid(row=1, column=0, columnspan=2, sticky="w")

        toolbar = tk.Frame(header, background=BACKGROUND)
        toolbar.grid(row=0, column=1, sticky="e")
        tk.Label(
            toolbar, text="Обновление, с", background=BACKGROUND, foreground=MUTED,
            font=(FONT, 10),
        ).pack(side="left", padx=(0, 6))
        picker = ttk.Combobox(
            toolbar, textvariable=self.interval, values=("1", "2", "5", "10"),
            state="readonly", width=3,
        )
        picker.pack(side="left", padx=(0, 10))
        picker.bind("<<ComboboxSelected>>", self.change_interval)
        self.report_button = ttk.Button(toolbar, text="Сохранить HTML-отчёт", command=self.export_report)
        self.report_button.pack(side="left")
        self.report_button.state(["disabled"])

        self.metric_card(page, 0, "Загрузка процессора", self.cpu, self.cpu_info, TEAL)
        self.metric_card(page, 1, "Использование памяти", self.memory, self.memory_info, BLUE)

        self.cpu_chart = UsageChart(page, "Загрузка процессора за время работы", TEAL)
        self.cpu_chart.grid(row=2, column=0, sticky="nsew", padx=(0, 6), pady=(12, 0))
        self.memory_chart = UsageChart(page, "Использование памяти за время работы", BLUE)
        self.memory_chart.grid(row=2, column=1, sticky="nsew", padx=(6, 0), pady=(12, 0))

        storage = tk.Frame(page, background=SURFACE, padx=18, pady=12)
        storage.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(12, 0))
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
        footer.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(9, 0))
        for variable in (self.status, self.report_status):
            tk.Label(
                footer, textvariable=variable, background=BACKGROUND, foreground=MUTED,
                font=(FONT, 10), anchor="w",
            ).pack(fill="x")

    def build_navigation(self, notebook):
        sidebar = tk.Frame(self.root, background=NAVY, padx=11, pady=18, width=172)
        sidebar.grid(row=0, column=0, sticky="ns")
        sidebar.grid_propagate(False)
        sidebar.columnconfigure(0, weight=1)
        tk.Label(
            sidebar, text="System Monitor", background=NAVY, foreground="#ffffff", font=(FONT, 15, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=8, pady=(4, 17))

        self.navigation = {}
        for row, tab in enumerate(notebook.tabs(), start=1):
            label = notebook.tab(tab, "text")
            if self.history_browser is not None and tab == str(self.history_browser):
                label = "История\nи настройки"
            button = ttk.Button(sidebar, text=label, command=lambda target=tab: notebook.select(target))
            button.grid(row=row, column=0, sticky="ew", pady=(0, 5))
            button.configure(style="Current.Navigation.TButton" if tab == notebook.select() else "Navigation.TButton")
            self.navigation[tab] = button

    def update_active_tab(self, event):
        selected = event.widget.select()
        for tab, button in self.navigation.items():
            button.configure(style="Current.Navigation.TButton" if tab == selected else "Navigation.TButton")
        if selected == str(self.process_browser):
            self.process_browser.refresh()
        elif self.history_browser is not None and selected == str(self.history_browser):
            self.history_browser.refresh()

    def record_event(self, category, operation, description, status):
        if self.database is not None:
            try:
                self.database.add_event(category, operation, description, status)
            except (OSError, sqlite3.Error) as error:
                self.storage_error = f"Ошибка записи в журнал. {error}"

    def save_workspace(self, path):
        self.apply_settings(replace(self.settings, workspace=path))

    def apply_settings(self, settings: Settings):
        try:
            if self.database is not None:
                self.database.save_settings(settings)
        except (OSError, sqlite3.Error) as error:
            self.interval.set(str(self.settings.refresh_seconds))
            messagebox.showerror("Настройки не сохранены", str(error), parent=self.root)
            return

        refresh_changed = settings.refresh_seconds != self.settings.refresh_seconds
        api_changed = (settings.api_port, settings.share_on_lan) != (self.settings.api_port, self.settings.share_on_lan)
        self.settings = settings
        self.interval.set(str(settings.refresh_seconds))
        current_root = self.file_browser.workspace.root if self.file_browser.workspace else None
        if current_root != settings.workspace:
            self.file_browser.set_workspace(settings.workspace)
        if self.history_browser is not None:
            self.history_browser.show_settings(settings)
            self.history_browser.status.set("Настройки сохранены.")
        if refresh_changed and self.sample_timer is not None:
            self.root.after_cancel(self.sample_timer)
            self.start_sample()
        if api_changed or self.api_server is None:
            self.configure_api()

    def configure_api(self):
        if self.api_server is not None:
            self.api_server.close()
            self.api_server = None
        try:
            self.api_server = StatusServer(lambda: self.api_payload, self.settings.api_port, self.settings.share_on_lan)
        except OSError as error:
            status = f"API не запущен. {error}"
        else:
            addresses = local_addresses() if self.settings.share_on_lan else ["127.0.0.1"]
            urls = ", ".join(f"http://{address}:{self.api_server.port}" for address in addresses)
            status = f"API доступен по адресу {urls}." if urls else "API запущен. IP-адрес локальной сети пока не найден."
        if self.history_browser is not None:
            self.history_browser.api_status.set(status)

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

    def collect(self, *, refresh_disks=False):
        if self.monitor is None:
            self.monitor = Monitor()
        return self.monitor.collect(refresh_disks=refresh_disks)

    def start_sample(self):
        self.sample_timer = None
        self.sample_job = self.executor.submit(self.collect_and_store)
        self.poll_sample()

    def collect_and_store(self):
        snapshot = self.collect()
        if self.database is not None and monotonic() - self.last_saved >= self.settings.save_seconds:
            try:
                self.database.add_sample(snapshot)
            except (OSError, sqlite3.Error) as error:
                self.storage_error = f"Ошибка записи в историю. {error}"
            else:
                self.last_saved = monotonic()
        return snapshot

    def poll_sample(self):
        if not self.sample_job.done():
            self.root.after(50, self.poll_sample)
            return
        try:
            self.update_sample(self.sample_job.result())
            if self.storage_error:
                self.status.set(self.storage_error)
                self.storage_error = ""
        except (OSError, psutil.Error) as error:
            self.status.set(f"Ошибка получения показателей. {error}")
        self.sample_job = None
        self.sample_timer = self.root.after(int(self.interval.get()) * 1000, self.start_sample)

    def change_interval(self, _event):
        self.apply_settings(replace(self.settings, refresh_seconds=int(self.interval.get())))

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
        self.cpu_chart.add_point(snapshot.collected_at, snapshot.cpu_percent)
        self.memory_chart.add_point(snapshot.collected_at, snapshot.memory_percent)
        self.status.set(f"Последнее обновление в {snapshot.collected_at:%H:%M:%S}")
        mounts = tuple(disk.mount for disk in snapshot.disks)
        if self.disk_picker["values"] != mounts:
            self.disk_picker.configure(values=mounts, state="readonly" if mounts else "disabled")
        if self.disk.get() not in mounts:
            self.disk.set(mounts[0] if mounts else "")
        self.update_disk()
        if self.report_job is None:
            self.report_button.state(["!disabled"])

    def update_disk(self, _event=None):
        disk = next((disk for disk in self.snapshot.disks if disk.mount == self.disk.get()), None)
        self.api_payload = status_payload(self.snapshot, disk)
        if disk is None:
            self.disk_info.set("Сведения о накопителях недоступны")
            self.disk_target = 0
        else:
            self.disk_info.set(
                f"{disk.percent:.1f} %  ·  Занято {format_bytes(disk.used)}"
                f" из {format_bytes(disk.total)}\nСвободно {format_bytes(disk.free)}"
            )
            self.disk_target = disk.percent
        if self.disk_animation is None:
            self.animate_disk()

    def animate_disk(self):
        current = self.disk_value.get()
        remaining = self.disk_target - current
        if abs(remaining) < 0.5:
            self.disk_value.set(self.disk_target)
            self.disk_animation = None
            return
        self.disk_value.set(current + remaining * 0.24)
        self.disk_animation = self.root.after(20, self.animate_disk)

    def export_report(self):
        selected = filedialog.asksaveasfilename(
            parent=self.root, title="Сохранить отчёт", defaultextension=".html",
            filetypes=[("HTML-отчёт", "*.html")],
            initialfile=f"system-monitor-{datetime.now():%Y-%m-%d_%H-%M-%S}.html",
        )
        if not selected:
            return
        path = Path(selected)
        self.report_button.state(["disabled"])
        self.report_status.set("Формирование отчёта…")
        self.report_job = self.executor.submit(self.create_report, path)
        self.poll_report()

    def create_report(self, path: Path):
        save_report(path, self.collect(refresh_disks=True), get_processes())
        return path

    def poll_report(self):
        if not self.report_job.done():
            self.root.after(60, self.poll_report)
            return
        job = self.report_job
        self.report_job = None
        self.report_button.state(["!disabled"])
        try:
            path = job.result()
        except (OSError, ValueError, psutil.Error) as error:
            self.report_status.set("Отчёт не сохранён")
            messagebox.showerror("Не удалось сохранить отчёт", str(error), parent=self.root)
            return
        self.report_status.set(f"Сохранён отчёт {path.name}")
        messagebox.showinfo("Отчёт сохранён", str(path), parent=self.root)

    def close(self):
        if self.api_server is not None:
            self.api_server.close()
        self.process_browser.worker.close()
        if self.history_browser is not None:
            self.history_browser.worker.close()
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()
