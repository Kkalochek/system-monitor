from dataclasses import dataclass
from pathlib import Path
from shutil import copyfileobj, rmtree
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
        target = self._entry_path(name)
        with target.open("xb"):
            pass
        return target

    def create_directory(self, name: str) -> Path:
        target = self._entry_path(name)
        target.mkdir()
        return target

    def copy_entry(self, name: str, destination: Path) -> Path:
        source = self._entry_path(name)
        directory = self._resolve_directory(destination)
        if not directory.is_dir():
            raise NotADirectoryError("Выберите папку назначения.")

        mode = source.lstat().st_mode
        if S_ISDIR(mode) and any(source.samefile(parent) for parent in (directory, *directory.parents)):
            raise ValueError("Нельзя скопировать папку в неё саму или в её подпапку.")

        target = directory / source.name
        self._copy(source, target, mode)
        return target

    def _copy(self, source: Path, target: Path, mode: int) -> None:
        if S_ISDIR(mode):
            target.mkdir()
            try:
                for child in source.iterdir():
                    self._copy(child, target / child.name, child.lstat().st_mode)
            except BaseException:
                rmtree(target)
                raise
        elif S_ISREG(mode):
            with source.open("rb") as original:
                destination_file = target.open("xb")
                try:
                    with destination_file:
                        copyfileobj(original, destination_file)
                except BaseException:
                    target.unlink()
                    raise
        else:
            raise ValueError(
                f"Объект «{source.name}» нельзя скопировать. Выберите обычный файл или папку без ссылок."
            )

    def _entry_path(self, name: str) -> Path:
        if not name.strip() or name in {".", ".."} or any(char in name for char in "/\\\x00"):
            raise ValueError("Введите имя файла или папки без разделителей пути.")
        return self._resolve_directory(self.current) / name

    def _resolve_directory(self, directory: Path) -> Path:
        target = directory.resolve(strict=True)
        if not target.is_relative_to(self.root):
            raise PermissionError("Папка находится за пределами рабочей папки.")
        return target
