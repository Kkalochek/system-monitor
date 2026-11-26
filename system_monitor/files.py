from dataclasses import dataclass
from pathlib import Path
from stat import S_ISDIR, S_ISLNK, S_ISREG


@dataclass(frozen=True)
class FileEntry:
    name: str
    kind: str


class FileWorkspace:
    def __init__(self, root: Path):
        self.root = root.resolve(strict=True)
        self.current = self.root

    def read_directory(self, directory: Path | None = None) -> list[FileEntry]:
        target = self._resolve_directory(self.current if directory is None else directory)
        entries = []
        for path in target.iterdir():
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                continue

            if S_ISDIR(mode):
                kind = "directory"
            elif S_ISREG(mode):
                kind = "file"
            elif S_ISLNK(mode):
                kind = "link"
            else:
                kind = "other"
            entries.append(FileEntry(path.name, kind))

        entries.sort(key=lambda entry: (entry.kind != "directory", entry.name.casefold(), entry.name))
        self.current = target
        return entries

    def create_file(self, name: str) -> Path:
        target = self._creation_path(name)
        with target.open("xb"):
            pass
        return target

    def create_directory(self, name: str) -> Path:
        target = self._creation_path(name)
        target.mkdir()
        return target

    def _creation_path(self, name: str) -> Path:
        if not name.strip() or name in {".", ".."} or any(char in name for char in "/\\\x00"):
            raise ValueError("Введите имя файла или папки без разделителей пути.")
        return self._resolve_directory(self.current) / name

    def _resolve_directory(self, directory: Path) -> Path:
        target = directory.resolve(strict=True)
        if not target.is_relative_to(self.root):
            raise PermissionError("Папка находится за пределами рабочей папки.")
        return target
