import os
from pathlib import Path
import subprocess
import sys

from system_monitor.metrics import Process, get_processes


def mac_application(selection: Path) -> Path | None:
    if selection.suffix.lower() == ".app" and selection.is_dir():
        return selection
    macos = selection.parent
    bundle = macos.parent.parent
    if macos.name == "MacOS" and macos.parent.name == "Contents" and bundle.suffix.lower() == ".app":
        return bundle
    return None


class ProcessManager:
    def __init__(self):
        self.children: dict[int, subprocess.Popen] = {}

    def snapshot(self) -> tuple[list[Process], set[int]]:
        self.children = {pid: child for pid, child in self.children.items() if child.poll() is None}
        return get_processes(), set(self.children)

    def start(self, selection: Path) -> int | None:
        executable = selection.resolve(strict=True)
        application = mac_application(executable) if sys.platform == "darwin" else None
        if application is not None:
            try:
                subprocess.run(["/usr/bin/open", "-a", str(application)], check=True,
                               capture_output=True, text=True, timeout=10)
            except subprocess.CalledProcessError as error:
                detail = (error.stderr or "").strip()
                raise OSError(f"macOS не удалось открыть «{application.stem}». {detail}".rstrip()) from error
            except subprocess.TimeoutExpired as error:
                raise TimeoutError(f"macOS не подтвердила открытие «{application.stem}» за 10 секунд.") from error
            return None

        if not executable.is_file() or not os.access(executable, os.X_OK):
            raise ValueError("Выберите исполняемый файл с правом запуска или приложение macOS.")
        child = subprocess.Popen(
            [str(executable)], cwd=executable.parent,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.children[child.pid] = child
        return child.pid

    def stop(self, pid: int) -> None:
        child = self.children.get(pid)
        if child is None:
            raise PermissionError("Можно завершать только тестовые процессы, запущенные из этой вкладки.")
        if child.poll() is not None:
            self.children.pop(pid)
            raise ProcessLookupError("Процесс уже завершился.")

        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired as error:
            raise TimeoutError("Процесс пока не завершился после запроса.") from error
        self.children.pop(pid)
