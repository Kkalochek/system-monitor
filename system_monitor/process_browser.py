from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from system_monitor.background import BackgroundJob
from system_monitor.metrics import format_bytes
from system_monitor.processes import ProcessManager
from system_monitor.storage import record_operation


class ProcessBrowser(ttk.Frame):
    def __init__(self, parent, record_event=None):
        super().__init__(parent, padding=(24, 18))
        self.manager = ProcessManager()
        self.record_event = record_event
        self.worker = BackgroundJob(self, "processes")
        self.owned: set[int] = set()
        self.status = tk.StringVar(master=self, value="Обновите список процессов.")

        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 10))
        self.refresh_button = ttk.Button(toolbar, text="Обновить список", command=self.refresh)
        self.refresh_button.pack(side="left")
        self.start_button = ttk.Button(toolbar, text="Запустить…", command=self.start_process)
        self.start_button.pack(side="left", padx=8)
        self.stop_button = ttk.Button(toolbar, text="Завершить…", command=self.stop_process, state="disabled")
        self.stop_button.pack(side="left")

        container = ttk.Frame(self)
        container.pack(fill="both", expand=True)
        self.table = ttk.Treeview(container, columns=("pid", "name", "memory"), show="headings", selectmode="browse")
        for column, label, width, stretch in (
            ("pid", "PID", 90, False), ("name", "Название", 430, True), ("memory", "Память", 145, False),
        ):
            self.table.heading(column, text=label)
            self.table.column(column, width=width, stretch=stretch)
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=self.table.yview)
        scrollbar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", lambda _event: self.update_buttons())
        ttk.Label(self, textvariable=self.status).pack(anchor="w", pady=(8, 0))

    def selected_pid(self) -> int | None:
        selection = self.table.selection()
        return int(selection[0]) if selection else None

    def update_buttons(self):
        available = not self.worker.busy
        for button in (self.refresh_button, self.start_button):
            button.configure(state="normal" if available else "disabled")
        can_stop = available and self.selected_pid() in self.owned
        self.stop_button.configure(state="normal" if can_stop else "disabled")

    def refresh(self, message: str = ""):
        self.run(self.manager.snapshot, lambda result: self.show_processes(result, message), "Чтение списка процессов…")

    def show_processes(self, result, message):
        processes, self.owned = result
        selection = self.selected_pid()
        self.table.delete(*self.table.get_children())
        for process in processes:
            self.table.insert("", "end", iid=str(process.pid), values=(
                process.pid, process.name, format_bytes(process.memory),
            ))
        if selection is not None and self.table.exists(str(selection)):
            self.table.selection_set(str(selection))
        self.status.set(message or f"Процессов: {len(processes)}. Можно завершать тестовые процессы, запущенные здесь.")
        self.update_buttons()

    def start_process(self):
        selected = filedialog.askopenfilename(parent=self.winfo_toplevel(), title="Выберите программу для запуска")
        if selected:
            path = Path(selected)
            self.run(
                lambda: self.process_operation("Запуск", selected, lambda: self.manager.start(path)),
                lambda pid: self.refresh(f"Запущен процесс PID {pid}." if pid is not None else
                                         f"Приложение «{path.stem}» открыто через macOS."),
                "Запуск процесса…",
            )

    def stop_process(self):
        pid = self.selected_pid()
        if pid is None or pid not in self.owned or self.worker.busy:
            return
        name = self.table.set(str(pid), "name")
        if messagebox.askyesno(
            "Завершить процесс", f"Завершить «{name}» (PID {pid})?",
            default=messagebox.NO, parent=self.winfo_toplevel(),
        ):
            self.run(
                lambda: self.process_operation("Завершение", f"{name} (PID {pid})", lambda: self.manager.stop(pid)),
                lambda _result: self.refresh(f"Процесс PID {pid} завершён."),
                "Завершение процесса…",
            )

    def process_operation(self, operation, description, action):
        if self.record_event is None:
            return action()
        return record_operation(self.record_event, "Процессы", operation, description, action)

    def run(self, operation, success, progress):
        if self.worker.busy:
            return
        self.status.set(progress)
        self.worker.start(operation, success, self.show_error)
        self.update_buttons()

    def show_error(self, error):
        self.status.set("Операция завершилась с ошибкой. Список можно обновить.")
        self.update_buttons()
        messagebox.showerror("Процессы", str(error), parent=self.winfo_toplevel())
