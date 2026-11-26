from tkinter import Tk

from system_monitor.ui import MonitorWindow


if __name__ == "__main__":
    root = Tk()
    MonitorWindow(root)
    root.mainloop()
