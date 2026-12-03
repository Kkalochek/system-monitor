from datetime import datetime
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from system_monitor.background import BackgroundJob
from system_monitor.storage import Database, Settings, history_bounds


class HistoryBrowser(ttk.Frame):
    def __init__(self, parent, database: Database, settings: Settings, save_settings):
        super().__init__(parent, padding=(24, 18))
        self.database = database
        self.save_settings = save_settings
        self.worker = BackgroundJob(self, "history")
        self.status = tk.StringVar(master=self)
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True)
        self.history_page = ttk.Frame(self.tabs, padding=12)
        self.events_page = ttk.Frame(self.tabs, padding=12)
        settings_page = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(self.history_page, text="История замеров")
        self.tabs.add(self.events_page, text="Журнал действий")
        self.tabs.add(settings_page, text="Настройки")

        filters = ttk.Frame(self.history_page)
        filters.pack(fill="x", pady=(0, 8))
        self.start_date = tk.StringVar(master=self)
        self.end_date = tk.StringVar(master=self)
        for label, variable in (("С (ГГГГ-ММ-ДД)", self.start_date), ("По", self.end_date)):
            ttk.Label(filters, text=label).pack(side="left", padx=(0, 5))
            ttk.Entry(filters, textvariable=variable, width=12).pack(side="left", padx=(0, 8))
        ttk.Button(filters, text="Показать", command=self.refresh).pack(side="left")
        ttk.Button(filters, text="Очистить…", command=lambda: self.clear("историю замеров", database.clear_history)).pack(
            side="right",
        )
        self.history_table = self.make_table(self.history_page, (("Время", 260), ("ЦП, %", 120), ("Память, %", 120)))

        actions = ttk.Frame(self.events_page)
        actions.pack(fill="x", pady=(0, 8))
        ttk.Button(actions, text="Обновить", command=self.refresh).pack(side="left")
        ttk.Button(actions, text="Очистить…", command=lambda: self.clear("журнал действий", database.clear_events)).pack(
            side="right",
        )
        self.events_table = self.make_table(self.events_page, (
            ("Время", 148), ("Раздел", 80), ("Операция", 118), ("Описание", 245), ("Результат", 100),
        ))

        self.workspace = tk.StringVar(master=self)
        self.refresh_seconds = tk.StringVar(master=self)
        self.save_seconds = tk.StringVar(master=self)
        self.port = tk.StringVar(master=self)
        self.share_on_lan = tk.BooleanVar(master=self)
        self.api_status = tk.StringVar(master=self)
        self.build_settings(settings_page)
        self.show_settings(settings)
        ttk.Label(self, textvariable=self.status).pack(anchor="w", pady=(8, 0))
        self.tabs.bind("<<NotebookTabChanged>>", lambda _event: self.refresh())

    def build_settings(self, page):
        page.columnconfigure(1, weight=1)
        fields = (
            ("Рабочая папка", self.workspace), ("Интервал обновления, с", self.refresh_seconds),
            ("Интервал записи в историю, с", self.save_seconds), ("Порт HTTP API", self.port),
        )
        for row, (label, variable) in enumerate(fields):
            ttk.Label(page, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=4)
            field = ttk.Entry(page, textvariable=variable, width=16)
            field.grid(row=row, column=1, sticky="ew" if row == 0 else "w", pady=4)
        ttk.Button(page, text="Выбрать…", command=self.choose_workspace).grid(row=0, column=2, padx=(8, 0))
        ttk.Checkbutton(
            page, text="Разрешить доступ к показателям из локальной сети", variable=self.share_on_lan,
        ).grid(row=4, column=0, columnspan=3, sticky="w", pady=5)
        ttk.Button(page, text="Сохранить настройки", command=self.submit_settings).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(8, 4),
        )
        ttk.Label(page, textvariable=self.api_status, wraplength=620).grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(6, 0),
        )

    @staticmethod
    def make_table(parent, fields):
        container = ttk.Frame(parent)
        container.pack(fill="both", expand=True)
        table = ttk.Treeview(container, columns=tuple(range(len(fields))), show="headings", selectmode="browse")
        for index, (title, width) in enumerate(fields):
            table.heading(index, text=title)
            table.column(index, width=width, minwidth=55)
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=table.yview)
        scrollbar.pack(side="right", fill="y")
        table.configure(yscrollcommand=scrollbar.set)
        table.pack(fill="both", expand=True)
        return table

    def choose_workspace(self):
        path = filedialog.askdirectory(parent=self.winfo_toplevel(), title="Выберите рабочую папку")
        if path:
            self.workspace.set(path)

    def show_settings(self, settings: Settings):
        self.workspace.set(str(settings.workspace) if settings.workspace else "")
        self.refresh_seconds.set(str(settings.refresh_seconds))
        self.save_seconds.set(str(settings.save_seconds))
        self.port.set(str(settings.api_port))
        self.share_on_lan.set(settings.share_on_lan)

    def submit_settings(self):
        try:
            settings = Settings.from_form(
                self.workspace.get().strip(), self.refresh_seconds.get(), self.save_seconds.get(),
                self.port.get(), self.share_on_lan.get(),
            )
            self.save_settings(settings)
        except (OSError, ValueError) as error:
            self.show_error(error)

    def refresh(self):
        selected = self.tabs.select()
        if self.worker.busy:
            return
        if selected == str(self.history_page):
            try:
                bounds = history_bounds(self.start_date.get().strip(), self.end_date.get().strip())
            except (ValueError, OverflowError):
                self.show_error(ValueError("Проверьте даты. Используйте ГГГГ-ММ-ДД и укажите начало не позже конца."))
                return
            self.worker.start(lambda: self.database.history(*bounds), self.show_history, self.show_error)
        elif selected == str(self.events_page):
            self.worker.start(self.database.events, self.show_events, self.show_error)

    def show_history(self, rows):
        self.fill(self.history_table, [
            (timestamp, f"{cpu:.1f}", f"{memory:.1f}") for timestamp, cpu, memory in rows
        ])

    def show_events(self, rows):
        self.fill(self.events_table, rows)

    def fill(self, table, rows):
        table.delete(*table.get_children())
        for timestamp, *values in rows:
            time = datetime.fromisoformat(timestamp).astimezone().strftime("%d.%m.%Y %H:%M:%S")
            table.insert("", "end", values=(time, *values))
        if self.tabs.select() == str(table.master.master):
            self.status.set(f"Записей показано: {len(rows)} из последних 500.")

    def clear(self, label, action):
        if self.worker.busy:
            return
        if messagebox.askyesno(
            "Подтвердите очистку", f"Очистить {label}?", default=messagebox.NO, parent=self.winfo_toplevel(),
        ):
            self.worker.start(action, lambda _result: self.refresh(), self.show_error)

    def show_error(self, error):
        self.status.set("Операция с историей или настройками завершилась с ошибкой.")
        messagebox.showerror("История и настройки", str(error), parent=self.winfo_toplevel())
