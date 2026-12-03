import os
from pathlib import Path
import plistlib
import subprocess

from system_monitor.metrics import Process, get_processes


def resolve_executable(selection: Path) -> Path:
    executable = selection.resolve(strict=True)
    if executable.is_dir() and executable.suffix.lower() == ".app":
        bundle = executable
        try:
            with (bundle / "Contents" / "Info.plist").open("rb") as file:
                name = plistlib.load(file).get("CFBundleExecutable")
        except (OSError, ValueError, TypeError, AttributeError) as error:
            raise ValueError("Не удалось прочитать сведения о приложении macOS.") from error
        if not isinstance(name, str) or name in {"", ".", ".."} or Path(name).name != name or "\x00" in name:
            raise ValueError("Не найден исполняемый файл приложения macOS.")
        executable = (bundle / "Contents" / "MacOS" / name).resolve(strict=True)
        if not executable.is_relative_to(bundle):
            raise ValueError("Исполняемый файл находится за пределами приложения macOS.")

    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError("Выберите исполняемый файл с правом запуска или приложение macOS.")
    return executable


class ProcessManager:
    def __init__(self):
        self.children: dict[int, subprocess.Popen] = {}

    def snapshot(self) -> tuple[list[Process], set[int]]:
        self.children = {pid: child for pid, child in self.children.items() if child.poll() is None}
        return get_processes(), set(self.children)

    def start(self, selection: Path) -> int:
        executable = resolve_executable(selection)
        child = subprocess.Popen(
            [str(executable)], cwd=executable.parent,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.children[child.pid] = child
        return child.pid

    def stop(self, pid: int) -> None:
        child = self.children.get(pid)
        if child is None:
            raise PermissionError("Можно завершать только процессы, запущенные в этой вкладке.")
        if child.poll() is not None:
            self.children.pop(pid)
            raise ProcessLookupError("Процесс уже завершился.")

        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired as error:
            raise TimeoutError("Процесс пока не завершился после запроса.") from error
        self.children.pop(pid)
