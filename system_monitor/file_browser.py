from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from stat import filemode
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from system_monitor.files import FileEntry, FileProperties, FileWorkspace
from system_monitor.metrics import format_bytes
from system_monitor.storage import record_operation


ENTRY_TYPES = {
    "directory": "Папка",
    "file": "Файл",
    "link": "Символическая ссылка",
    "other": "Другой объект",
}


class FileBrowser(ttk.Frame):
    def __init__(self, parent, save_workspace=None, record_event=None):
        super().__init__(parent, padding=(24, 18))
        self.workspace: FileWorkspace | None = None
        self.save_workspace = save_workspace
        self.record_event = record_event
        self.entries: dict[str, FileEntry] = {}
        self.path = tk.StringVar(master=self)
        self.status = tk.StringVar(master=self, value="Выберите рабочую папку.")

        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        toolbar = ttk.Frame(self)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Button(toolbar, text="Выбрать рабочую папку", command=self.choose_workspace).pack(side="left")
        self.up_button = ttk.Button(toolbar, text="На уровень выше", command=self.go_up, state="disabled")
        self.up_button.pack(side="left", padx=8)
        self.refresh_button = ttk.Button(toolbar, text="Обновить", command=self.refresh, state="disabled")
        self.refresh_button.pack(side="left")

        path_bar = ttk.Frame(self)
        path_bar.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(path_bar, text="Текущая папка").pack(side="left", padx=(0, 8))
        ttk.Entry(path_bar, textvariable=self.path, state="readonly").pack(side="left", fill="x", expand=True)

        actions = ttk.Frame(self)
        actions.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        creation_actions = ttk.Frame(actions)
        creation_actions.pack(anchor="w", pady=(0, 5))
        self.create_file_button = ttk.Button(
            creation_actions, text="Создать файл", state="disabled",
            command=lambda: self.create_entry("Создать файл", FileWorkspace.create_file),
        )
        self.create_file_button.pack(side="left")
        self.create_directory_button = ttk.Button(
            creation_actions, text="Создать папку", state="disabled",
            command=lambda: self.create_entry("Создать папку", FileWorkspace.create_directory),
        )
        self.create_directory_button.pack(side="left", padx=8)
        entry_actions = ttk.Frame(actions)
        entry_actions.pack(anchor="w")
        self.copy_button = ttk.Button(entry_actions, text="Копировать…", command=self.copy_entry, state="disabled")
        self.copy_button.pack(side="left")
        self.move_button = ttk.Button(entry_actions, text="Переместить…", command=self.move_entry, state="disabled")
        self.move_button.pack(side="left", padx=8)
        self.rename_button = ttk.Button(entry_actions, text="Переименовать…", command=self.rename_entry, state="disabled")
        self.rename_button.pack(side="left")
        self.delete_button = ttk.Button(entry_actions, text="Удалить…", command=self.delete_entry, state="disabled")
        self.delete_button.pack(side="left", padx=8)
        self.properties_button = ttk.Button(
            entry_actions, text="Свойства…", command=self.show_file_properties, state="disabled",
        )
        self.properties_button.pack(side="left")

        table_frame = ttk.Frame(self)
        table_frame.grid(row=3, column=0, sticky="nsew")
        self.table = ttk.Treeview(table_frame, columns=("name", "type"), show="headings", selectmode="browse")
        self.table.heading("name", text="Имя")
        self.table.heading("type", text="Тип")
        self.table.column("name", width=430)
        self.table.column("type", width=165, stretch=False)
        self.table.bind("<Double-1>", self.open_clicked_entry)
        self.table.bind("<Return>", lambda _event: self.open_entry(self.table.focus()))
        self.table.bind("<<TreeviewSelect>>", self.update_selection_buttons)
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)

        ttk.Label(self, textvariable=self.status).grid(row=4, column=0, sticky="w", pady=(8, 0))

    def choose_workspace(self):
        initial = self.workspace.root if self.workspace else Path.home()
        parent = self.winfo_toplevel()
        selected = filedialog.askdirectory(parent=parent, title="Выберите рабочую папку", initialdir=str(initial))
        if not selected:
            return
        if self.set_workspace(Path(selected)) and self.save_workspace is not None:
            self.save_workspace(self.workspace.root)

    def set_workspace(self, path: Path | None) -> bool:
        if path is None:
            self.workspace = None
            self.table.delete(*self.table.get_children())
            self.entries.clear()
            self.path.set("")
            self.status.set("Выберите рабочую папку.")
            for button in (self.up_button, self.refresh_button, self.create_file_button, self.create_directory_button):
                button.configure(state="disabled")
            self.update_selection_buttons()
            return True
        try:
            workspace = FileWorkspace(path)
        except (OSError, RuntimeError) as error:
            messagebox.showerror("Не удалось выбрать папку", str(error), parent=self.winfo_toplevel())
            return False
        return self.show_directory(workspace)

    def show_directory(self, workspace: FileWorkspace, directory: Path | None = None) -> bool:
        try:
            entries = workspace.read_directory(directory)
        except (OSError, RuntimeError) as error:
            messagebox.showerror("Не удалось открыть папку", str(error), parent=self.winfo_toplevel())
            return False

        self.workspace = workspace
        self.table.delete(*self.table.get_children())
        self.entries.clear()
        for entry in entries:
            row = self.table.insert("", "end", values=(entry.name, ENTRY_TYPES[entry.kind]))
            self.entries[row] = entry
        self.path.set(str(workspace.current))
        self.status.set(f"Объектов: {len(entries)}" if entries else "Папка пуста.")
        self.up_button.configure(state="disabled" if workspace.current == workspace.root else "normal")
        self.refresh_button.configure(state="normal")
        self.create_file_button.configure(state="normal")
        self.create_directory_button.configure(state="normal")
        self.update_selection_buttons()
        return True

    def file_operation(self, operation, description, action):
        if self.record_event is None:
            return action()
        return record_operation(self.record_event, "Файлы", operation, description, action)

    def selected_entry(self) -> FileEntry | None:
        selection = self.table.selection()
        return self.entries.get(selection[0]) if selection else None

    def update_selection_buttons(self, _event=None):
        entry = self.selected_entry()
        enabled = entry is not None and entry.kind in {"file", "directory"}
        for button in (self.copy_button, self.move_button, self.rename_button, self.delete_button):
            button.configure(state="normal" if enabled else "disabled")
        is_file = entry is not None and entry.kind == "file"
        self.properties_button.configure(state="normal" if is_file else "disabled")

    def show_file_properties(self):
        workspace = self.workspace
        entry = self.selected_entry()
        if workspace is None or entry is None or entry.kind != "file":
            return

        parent = self.winfo_toplevel()
        title = "Свойства файла"
        try:
            properties = workspace.file_properties(entry.name)
            dialog = FilePropertiesDialog(parent, properties)
            if dialog.result is None or dialog.result == properties.read_only:
                return
            action = "включено" if dialog.result else "выключено"
            self.file_operation(
                "Права доступа", f"{properties.path} — только чтение {action}",
                lambda: workspace.set_read_only(properties, dialog.result),
            )
        except FileNotFoundError:
            messagebox.showerror(title, "Файл или текущая папка больше недоступны.", parent=parent)
            return
        except PermissionError as error:
            detail = "Недостаточно прав для операции с файлом." if error.errno else str(error)
            messagebox.showerror(title, detail, parent=parent)
            return
        except (ValueError, OSError, RuntimeError) as error:
            messagebox.showerror(title, str(error), parent=parent)
            return

        self.status.set(f"Права файла «{entry.name}» сохранены.")

    def copy_entry(self):
        self.transfer_entry(FileWorkspace.copy_entry, action="скопировать", result="скопирован")

    def move_entry(self):
        self.transfer_entry(FileWorkspace.move_entry, action="переместить", result="перемещён")

    def transfer_entry(
        self, transfer: Callable[[FileWorkspace, str, Path], Path], *, action: str, result: str,
    ):
        workspace = self.workspace
        entry = self.selected_entry()
        if workspace is None or entry is None or entry.kind not in {"file", "directory"}:
            return

        parent = self.winfo_toplevel()
        destination = filedialog.askdirectory(
            parent=parent, title="Выберите папку назначения", initialdir=str(workspace.root), mustexist=True,
        )
        if not destination:
            return

        title = f"Не удалось {action}"
        try:
            target = self.file_operation(
                action.capitalize(), f"{workspace.current / entry.name} → {destination}",
                lambda: transfer(workspace, entry.name, Path(destination)),
            )
        except FileExistsError:
            messagebox.showerror(title, f"Имя «{entry.name}» уже занято в папке назначения.", parent=parent)
            return
        except FileNotFoundError:
            messagebox.showerror(title, "Исходный объект или папка назначения больше недоступны.", parent=parent)
            return
        except PermissionError as error:
            detail = f"Недостаточно прав, чтобы {action} объект." if error.errno else str(error)
            messagebox.showerror(title, detail, parent=parent)
            return
        except (ValueError, OSError, RuntimeError) as error:
            messagebox.showerror(title, str(error), parent=parent)
            return

        self.show_directory(workspace, target.parent)
        self.status.set(f"Объект «{target.name}» {result}.")

    def rename_entry(self):
        workspace = self.workspace
        entry = self.selected_entry()
        if workspace is None or entry is None or entry.kind not in {"file", "directory"}:
            return

        parent = self.winfo_toplevel()
        name = simpledialog.askstring("Переименовать", "Введите новое имя", initialvalue=entry.name, parent=parent)
        if name is None or name == entry.name:
            return

        title = "Не удалось переименовать"
        try:
            renamed = self.file_operation(
                "Переименование", f"{workspace.current / entry.name} → {name}",
                lambda: workspace.rename_entry(entry.name, name),
            )
        except FileExistsError:
            messagebox.showerror(title, f"Имя «{name}» уже занято в текущей папке.", parent=parent)
            return
        except FileNotFoundError:
            messagebox.showerror(title, "Исходный объект или текущая папка больше недоступны.", parent=parent)
            return
        except PermissionError as error:
            detail = "Недостаточно прав для переименования." if error.errno else str(error)
            messagebox.showerror(title, detail, parent=parent)
            return
        except (ValueError, OSError, RuntimeError) as error:
            messagebox.showerror(title, str(error), parent=parent)
            return

        self.refresh()
        self.status.set(f"Объект «{entry.name}» переименован в «{renamed.name}».")

    def delete_entry(self):
        workspace = self.workspace
        entry = self.selected_entry()
        if workspace is None or entry is None or entry.kind not in {"file", "directory"}:
            return

        parent = self.winfo_toplevel()
        title = "Не удалось удалить"
        try:
            deleted = self.file_operation(
                "Удаление", str(workspace.current / entry.name),
                lambda: workspace.delete_entry(entry.name, self.confirm_delete),
            )
        except FileNotFoundError:
            messagebox.showerror(title, "Объект или текущая папка больше недоступны.", parent=parent)
            return
        except PermissionError as error:
            detail = "Недостаточно прав для удаления." if error.errno else str(error)
            messagebox.showerror(title, detail, parent=parent)
            return
        except (ValueError, OSError, RuntimeError) as error:
            messagebox.showerror(title, str(error), parent=parent)
            return

        if deleted:
            self.refresh()
            self.status.set(f"Объект «{entry.name}» удалён.")

    def confirm_delete(self, target: Path, is_directory: bool) -> bool:
        question = (
            f"Удалить папку «{target.name}» со всем её содержимым?"
            if is_directory else f"Удалить файл «{target.name}»?"
        )
        return messagebox.askyesno(
            "Подтверждение удаления", question, detail=f"{target}\nУдаление необратимо.",
            default=messagebox.NO, parent=self.winfo_toplevel(),
        )

    def create_entry(self, title: str, create: Callable[[FileWorkspace, str], Path]):
        workspace = self.workspace
        if workspace is None:
            return

        parent = self.winfo_toplevel()
        name = simpledialog.askstring(title, "Введите имя", parent=parent)
        if name is None:
            return

        try:
            created = self.file_operation(title, str(workspace.current / name), lambda: create(workspace, name))
        except FileExistsError:
            messagebox.showerror(title, f"Имя «{name}» уже занято в текущей папке.", parent=parent)
            return
        except FileNotFoundError:
            messagebox.showerror(title, "Текущая папка больше недоступна.", parent=parent)
            return
        except PermissionError as error:
            detail = "Недостаточно прав для записи в текущую папку." if error.errno else str(error)
            messagebox.showerror(title, detail, parent=parent)
            return
        except (ValueError, OSError, RuntimeError) as error:
            messagebox.showerror(title, str(error), parent=parent)
            return

        self.refresh()
        self.status.set(f"Объект «{created.name}» создан.")

    def go_up(self):
        if self.workspace is not None and self.workspace.current != self.workspace.root:
            self.show_directory(self.workspace, self.workspace.current.parent)

    def refresh(self):
        if self.workspace is not None:
            self.show_directory(self.workspace)

    def open_clicked_entry(self, event):
        self.open_entry(self.table.identify_row(event.y))

    def open_entry(self, row: str):
        entry = self.entries.get(row)
        if self.workspace is not None and entry is not None and entry.kind == "directory":
            self.show_directory(self.workspace, self.workspace.current / entry.name)


class FilePropertiesDialog(simpledialog.Dialog):
    def __init__(self, parent, properties: FileProperties):
        self.properties = properties
        self.read_only = tk.BooleanVar(master=parent, value=properties.read_only)
        super().__init__(parent, title="Свойства файла")

    def body(self, master):
        path = self.properties.path
        metadata = self.properties.metadata
        size = format_bytes(metadata.st_size)
        if metadata.st_size >= 1024:
            size += f" ({metadata.st_size} Б)"
        created_at = getattr(metadata, "st_birthtime", None)
        values = (
            ("Имя", path.name),
            ("Расширение", path.suffix or "Без расширения"),
            ("Полный путь", str(path)),
            ("Размер", size),
            ("Изменён", self.format_date(metadata.st_mtime)),
            ("Создан", self.format_date(created_at)),
            ("Права доступа", filemode(metadata.st_mode)),
        )

        master.columnconfigure(1, weight=1)
        for row, (label, value) in enumerate(values):
            ttk.Label(master, text=label).grid(row=row, column=0, sticky="w", padx=(6, 12), pady=3)
            field = ttk.Entry(master, width=48)
            field.insert(0, value)
            field.configure(state="readonly")
            field.grid(row=row, column=1, sticky="ew", padx=(0, 6), pady=3)

        checkbox = ttk.Checkbutton(master, text="Только чтение для владельца", variable=self.read_only)
        checkbox.grid(row=len(values), column=0, columnspan=2, sticky="w", padx=6, pady=(8, 0))
        return checkbox

    def buttonbox(self):
        buttons = ttk.Frame(self)
        buttons.pack(anchor="e", padx=11, pady=(4, 11))
        ttk.Button(buttons, text="Сохранить", command=self.ok).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Отмена", command=self.cancel).pack(side="left")
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)

    def apply(self):
        self.result = self.read_only.get()

    @staticmethod
    def format_date(timestamp: float | None) -> str:
        if timestamp is None:
            return "Недоступно"
        return datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y %H:%M:%S")
