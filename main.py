import os
from pathlib import Path
import sqlite3
import sys


def use_project_environment():
    script = Path(__file__).resolve()
    environment = script.parent / ".venv"
    interpreter = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if Path(sys.prefix).resolve() != environment.resolve() and interpreter.is_file():
        try:
            os.execv(interpreter, [str(interpreter), str(script), *sys.argv[1:]])
        except OSError as error:
            raise SystemExit(f"Не удалось запустить Python из .venv. {error}") from None


def main():
    try:
        from tkinter import TclError, Tk, messagebox

        from system_monitor.storage import Database
        from system_monitor.ui import MonitorWindow
    except ModuleNotFoundError as error:
        if error.name not in {"tkinter", "_tkinter", "psutil", "fastapi", "uvicorn"}:
            raise
        use_project_environment()
        raise SystemExit(
            f"Не найден модуль {error.name}. Настрой Python по разделу «Запуск на Mac» в README.md."
        ) from None

    try:
        root = Tk()
    except TclError as error:
        raise SystemExit(f"Не удалось открыть окно System Monitor. {error}") from None
    default_path = Path.home() / "Library" / "Application Support" / "System Monitor" / "monitor.sqlite3"
    try:
        database = Database(Path(os.environ.get("SYSTEM_MONITOR_DB", str(default_path))).expanduser())
    except (OSError, sqlite3.Error) as error:
        messagebox.showwarning("История недоступна", str(error), parent=root)
        database = None
    MonitorWindow(root, database)
    root.mainloop()


if __name__ == "__main__":
    main()
