import os
from pathlib import Path
import sqlite3
from tkinter import Tk
from tkinter import messagebox

from system_monitor.storage import Database
from system_monitor.ui import MonitorWindow


if __name__ == "__main__":
    root = Tk()
    default_path = Path.home() / "Library" / "Application Support" / "System Monitor" / "monitor.sqlite3"
    try:
        database = Database(Path(os.environ.get("SYSTEM_MONITOR_DB", str(default_path))).expanduser())
    except (OSError, sqlite3.Error) as error:
        messagebox.showwarning("История недоступна", str(error), parent=root)
        database = None
    MonitorWindow(root, database)
    root.mainloop()
