from collections.abc import Callable
from contextlib import ExitStack
import ctypes
from dataclasses import dataclass
from errno import EEXIST, ENOTSUP, EXDEV
import os
from pathlib import Path
from shutil import copyfileobj, rmtree
from stat import S_IMODE, S_ISDIR, S_ISLNK, S_ISREG, S_IWUSR


RENAME_EXCL = 0x00000004  # macOS: отказ, если имя назначения уже занято.


@dataclass(frozen=True)
class FileEntry:
    name: str
    kind: str


@dataclass(frozen=True)
class FileProperties:
    path: Path
    metadata: os.stat_result

    @property
    def read_only(self) -> bool:
        return (self.metadata.st_mode & S_IWUSR) == 0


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

    def file_properties(self, name: str) -> FileProperties:
        target = self._entry_path(name)
        metadata = target.lstat()
        if not S_ISREG(metadata.st_mode):
            raise ValueError("Выберите обычный файл.")
        return FileProperties(target, metadata)

    def set_read_only(self, properties: FileProperties, enabled: bool) -> None:
        target = self._entry_path(properties.path.name)
        if target != properties.path:
            raise ValueError("Текущая папка изменилась. Откройте свойства файла заново.")
        if not hasattr(os, "O_NOFOLLOW_ANY"):
            raise OSError("Изменение прав с проверкой пути недоступно на этой системе.")

        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW_ANY
        parent_fd = os.open(target.parent, flags)
        try:
            current = os.stat(target.name, dir_fd=parent_fd, follow_symlinks=False)
            if not S_ISREG(current.st_mode) or not os.path.samestat(properties.metadata, current):
                raise ValueError("Файл изменился. Откройте его свойства заново.")

            mode = S_IMODE(current.st_mode)
            updated = mode & ~S_IWUSR if enabled else mode | S_IWUSR
            if updated != mode:
                if current.st_nlink > 1:
                    raise ValueError("У файла несколько жёстких ссылок. Изменение прав затронуло бы их все.")
                os.chmod(target.name, updated, dir_fd=parent_fd, follow_symlinks=False)
        finally:
            os.close(parent_fd)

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
        source, target, mode = self._transfer_paths(name, destination, action="скопировать")
        self._copy(source, target, mode)
        return target

    def move_entry(self, name: str, destination: Path) -> Path:
        source, target, mode = self._transfer_paths(name, destination, action="переместить")
        if not (S_ISREG(mode) or S_ISDIR(mode)):
            raise ValueError("Выберите обычный файл или папку.")

        self._rename_exclusive(source, target)
        return target

    def rename_entry(self, name: str, new_name: str) -> Path:
        source = self._entry_path(name)
        self._validate_name(new_name)
        mode = source.lstat().st_mode
        if not (S_ISREG(mode) or S_ISDIR(mode)):
            raise ValueError("Выберите обычный файл или папку.")

        target = source.with_name(new_name)
        self._rename_exclusive(source, target)
        return target

    def delete_entry(self, name: str, confirm: Callable[[Path, bool], bool]) -> bool:
        target = self._entry_path(name)
        original = target.lstat()
        is_directory = S_ISDIR(original.st_mode)
        if not (is_directory or S_ISREG(original.st_mode)):
            raise ValueError("Выберите обычный файл или папку.")
        if not hasattr(os, "O_NOFOLLOW_ANY"):
            raise OSError("Удаление с проверкой пути недоступно на этой системе.")
        if not confirm(target, is_directory):
            return False

        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW_ANY
        parent_fd = os.open(target.parent, flags)
        try:
            current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            if not os.path.samestat(original, current):
                raise ValueError("Объект изменился во время подтверждения. Обновите список и выберите его заново.")

            if is_directory:
                self._delete_directory(name, parent_fd, os.fstat(parent_fd).st_dev)
            else:
                os.unlink(name, dir_fd=parent_fd)
        finally:
            os.close(parent_fd)
        return True

    def _delete_directory(self, name: str, parent_fd: int, device: int) -> None:
        # Относительные операции по дескриптору обходят только открытое дерево папок.
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        directory_fd = os.open(name, flags, dir_fd=parent_fd)
        try:
            if os.fstat(directory_fd).st_dev != device:
                raise PermissionError("Удаление содержимого подключённого тома недоступно.")
            with os.scandir(directory_fd) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        self._delete_directory(entry.name, directory_fd, device)
                    else:
                        os.unlink(entry.name, dir_fd=directory_fd)
        finally:
            os.close(directory_fd)
        os.rmdir(name, dir_fd=parent_fd)

    def _transfer_paths(self, name: str, destination: Path, *, action: str) -> tuple[Path, Path, int]:
        source = self._entry_path(name)
        directory = self._resolve_directory(destination)
        if not directory.is_dir():
            raise NotADirectoryError("Выберите папку назначения.")

        mode = source.lstat().st_mode
        if S_ISDIR(mode) and any(source.samefile(parent) for parent in (directory, *directory.parents)):
            raise ValueError(f"Нельзя {action} папку в неё саму или в её подпапку.")

        return source, directory / source.name, mode

    def _rename_exclusive(self, source: Path, target: Path) -> None:
        if not hasattr(os, "O_NOFOLLOW_ANY"):
            raise OSError("Смена имени или пути с защитой от перезаписи недоступна на этой системе.")

        rename = ctypes.CDLL(None, use_errno=True).renameatx_np
        rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        rename.restype = ctypes.c_int

        # Открываем обе папки от выбранного корня и запрещаем переход по ссылкам.
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW_ANY
        with ExitStack() as directories:
            root_fd = os.open(self.root, flags)
            directories.callback(os.close, root_fd)
            source_fd = os.open(source.parent.relative_to(self.root), flags, dir_fd=root_fd)
            directories.callback(os.close, source_fd)
            target_fd = os.open(target.parent.relative_to(self.root), flags, dir_fd=root_fd)
            directories.callback(os.close, target_fd)

            if source.name == target.name and os.path.samestat(os.fstat(source_fd), os.fstat(target_fd)):
                raise FileExistsError(EEXIST, os.strerror(EEXIST), target)

            if rename(source_fd, os.fsencode(source.name), target_fd, os.fsencode(target.name), RENAME_EXCL) == 0:
                return
            error = ctypes.get_errno()

        if error == EXDEV:
            raise OSError("Перемещение доступно внутри одного тома.")
        if error == ENOTSUP:
            raise OSError("Этот том не поддерживает смену имени или пути с защитой от перезаписи.")
        raise OSError(error, os.strerror(error), source, None, target)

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
        self._validate_name(name)
        return self._resolve_directory(self.current) / name

    @staticmethod
    def _validate_name(name: str) -> None:
        if not name.strip() or name in {".", ".."} or any(char in name for char in "/\\\x00"):
            raise ValueError("Введите имя файла или папки без разделителей пути.")

    def _resolve_directory(self, directory: Path) -> Path:
        target = directory.resolve(strict=True)
        if not target.is_relative_to(self.root):
            raise PermissionError("Папка находится за пределами рабочей папки.")
        return target
