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
        target = self.current if directory is None else directory
        target = target.resolve(strict=True)
        if not target.is_relative_to(self.root):
            raise PermissionError("Папка находится за пределами рабочей папки.")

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
