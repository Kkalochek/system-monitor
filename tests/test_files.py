import os
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from system_monitor.files import FileEntry, FileWorkspace


MOVE_SUPPORTED = hasattr(os, "O_NOFOLLOW_ANY")


class FileWorkspaceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.root = self.base / "Рабочая папка"
        self.root.mkdir()
        self.workspace = FileWorkspace(self.root)

    def test_lists_entries_and_navigates_between_directories(self):
        documents = self.root / "Документы"
        documents.mkdir()
        (self.root / "a.txt").touch()
        (self.root / "B.txt").touch()
        entries = [
            FileEntry("Документы", "directory"),
            FileEntry("a.txt", "file"),
            FileEntry("B.txt", "file"),
        ]

        self.assertEqual(self.workspace.read_directory(), entries)
        self.assertEqual(self.workspace.read_directory(documents), [])
        self.assertEqual(self.workspace.current, documents)

        with self.assertRaises(FileNotFoundError):
            self.workspace.read_directory(documents / "Нет такой папки")
        self.assertEqual(self.workspace.current, documents)

        self.assertEqual(self.workspace.read_directory(documents.parent), entries)
        self.assertEqual(self.workspace.current, self.root)

    def test_creates_entries_and_reads_file_properties(self):
        notes = self.workspace.create_file("Заметки.txt")
        self.assertEqual(notes, self.root / "Заметки.txt")
        self.assertEqual(notes.read_bytes(), b"")
        entries = [FileEntry(notes.name, "file")]
        self.assertEqual(self.workspace.read_directory(), entries)

        invalid_names = ("", "  ", ".", "..", "../Вне папки", "folder/file", "folder\\file", "a\x00b")
        for name in invalid_names:
            for create in (self.workspace.create_file, self.workspace.create_directory):
                with self.subTest(operation=create.__name__, name=name), self.assertRaises(ValueError):
                    create(name)
            with self.subTest(operation="rename", name=name), self.assertRaises(ValueError):
                self.workspace.rename_entry(notes.name, name)
            confirmation = Mock(return_value=True)
            with self.subTest(operation="delete", name=name), self.assertRaises(ValueError):
                self.workspace.delete_entry(name, confirmation)
            confirmation.assert_not_called()
        self.assertEqual(self.workspace.read_directory(), entries)
        self.assertFalse((self.base / "Вне папки").exists())

        notes.write_bytes(b"draft")
        notes.chmod(0o664)
        modified_at = 1_700_000_000
        os.utime(notes, (modified_at, modified_at))
        properties = self.workspace.file_properties(notes.name)
        self.assertEqual(properties.path, notes)
        self.assertEqual(properties.path.suffix, ".txt")
        self.assertEqual(properties.metadata.st_size, 5)
        self.assertEqual(properties.metadata.st_mtime, modified_at)
        self.assertFalse(properties.read_only)

        if MOVE_SUPPORTED:
            self.workspace.set_read_only(properties, True)
            updated = self.workspace.file_properties(notes.name)
            self.assertTrue(updated.read_only)
            self.assertEqual(S_IMODE(updated.metadata.st_mode), 0o464)
            self.workspace.set_read_only(updated, False)
            self.assertEqual(S_IMODE(notes.stat().st_mode), 0o664)
            self.assertEqual(notes.read_bytes(), b"draft")

            outside_link = self.base / "Другое имя заметок.txt"
            outside_link.hardlink_to(notes)
            with self.assertRaisesRegex(ValueError, "жёстких ссылок"):
                self.workspace.set_read_only(properties, True)
            self.assertEqual(S_IMODE(outside_link.stat().st_mode), 0o664)

        documents = self.root / "Документы"
        documents.mkdir()
        self.workspace.read_directory(documents)
        created = self.workspace.create_directory("Новая папка")
        self.assertEqual(created, documents / "Новая папка")
        self.assertEqual(self.workspace.current, documents)
        self.assertEqual(self.workspace.read_directory(), [FileEntry(created.name, "directory")])

    def test_copies_file_and_directory_and_cleans_up_on_error(self):
        documents = self.root / "Документы"
        nested = documents / "Черновики"
        nested.mkdir(parents=True)
        notes = documents / "Заметки.txt"
        notes.write_bytes(b"original")
        (nested / "Черновик.txt").write_bytes(b"draft")
        (documents / "Пустая папка").mkdir()
        archive = self.root / "Архив"
        archive.mkdir()

        self.workspace.read_directory(documents)
        copied_file = self.workspace.copy_entry(notes.name, self.root)
        self.assertEqual(copied_file, self.root / notes.name)
        self.assertEqual(copied_file.read_bytes(), b"original")
        self.assertEqual(notes.read_bytes(), b"original")
        self.assertEqual(self.workspace.current, documents)

        self.workspace.read_directory(self.root)
        copied_directory = self.workspace.copy_entry(documents.name, archive)
        self.assertEqual(copied_directory, archive / documents.name)
        self.assertEqual((copied_directory / nested.name / "Черновик.txt").read_bytes(), b"draft")
        self.assertTrue((copied_directory / "Пустая папка").is_dir())
        self.assertTrue(documents.is_dir())

        outside_file = self.base / "Личный файл.txt"
        outside_file.write_bytes(b"private")
        link = documents / "Ссылка"
        link.symlink_to(outside_file)
        destination = self.root / "Место для второй копии"
        destination.mkdir()

        with self.assertRaises(ValueError):
            self.workspace.copy_entry(documents.name, destination)
        self.assertEqual(list(destination.iterdir()), [])
        self.assertTrue(link.is_symlink())
        self.assertEqual(outside_file.read_bytes(), b"private")

    @unittest.skipUnless(MOVE_SUPPORTED, "Требуется поддержка смены имени или пути в macOS")
    def test_moves_renames_and_deletes_files_and_directories(self):
        documents = self.root / "Документы"
        nested = documents / "Черновики"
        nested.mkdir(parents=True)
        notes = documents / "Заметки.txt"
        notes.write_bytes(b"original")
        original_inode = notes.stat().st_ino
        (nested / "Черновик.txt").write_bytes(b"draft")
        archive = self.root / "Архив"
        archive.mkdir()

        self.workspace.read_directory(documents)
        moved_file = self.workspace.move_entry(notes.name, self.root)
        self.assertEqual(moved_file, self.root / notes.name)
        self.assertEqual(moved_file.read_bytes(), b"original")
        self.assertEqual(moved_file.stat().st_ino, original_inode)
        self.assertFalse(notes.exists())
        self.assertEqual(self.workspace.current, documents)

        self.workspace.read_directory(self.root)
        moved_directory = self.workspace.move_entry(documents.name, archive)
        self.assertEqual(moved_directory, archive / documents.name)
        self.assertEqual((moved_directory / nested.name / "Черновик.txt").read_bytes(), b"draft")
        self.assertFalse(documents.exists())

        renamed_file = self.workspace.rename_entry(moved_file.name, "Готово.txt")
        self.assertEqual(renamed_file, self.root / "Готово.txt")
        self.assertEqual(renamed_file.read_bytes(), b"original")
        self.assertFalse(moved_file.exists())
        with self.assertRaises(FileExistsError):
            self.workspace.rename_entry(renamed_file.name, renamed_file.name)

        lowercase_file = self.workspace.rename_entry(renamed_file.name, "готово.txt")
        self.assertIn(FileEntry(lowercase_file.name, "file"), self.workspace.read_directory())
        self.assertEqual(lowercase_file.stat().st_ino, original_inode)

        self.workspace.read_directory(archive)
        renamed_directory = self.workspace.rename_entry(moved_directory.name, "Материалы")
        self.assertEqual(renamed_directory, archive / "Материалы")
        self.assertFalse(moved_directory.exists())
        self.assertEqual((renamed_directory / nested.name / "Черновик.txt").read_bytes(), b"draft")
        self.assertEqual(self.workspace.current, archive)

        outside = self.base / "Отдельная папка"
        outside.mkdir()
        outside_file = outside / "Личный файл.txt"
        outside_file.write_bytes(b"keep")
        (renamed_directory / "Ссылка").symlink_to(outside, target_is_directory=True)

        confirmation = Mock(return_value=False)
        self.assertFalse(self.workspace.delete_entry(renamed_directory.name, confirmation))
        confirmation.assert_called_once_with(renamed_directory, True)
        self.assertTrue((renamed_directory / nested.name / "Черновик.txt").is_file())

        confirmation = Mock(return_value=True)
        self.assertTrue(self.workspace.delete_entry(renamed_directory.name, confirmation))
        confirmation.assert_called_once_with(renamed_directory, True)
        self.assertFalse(renamed_directory.exists())
        self.assertEqual(outside_file.read_bytes(), b"keep")

        self.workspace.read_directory(self.root)
        original_location = lowercase_file.with_name("Сохранённый оригинал.txt")

        def replace_before_confirm(target, _is_directory):
            target.rename(original_location)
            target.write_bytes(b"replacement")
            return True

        with self.assertRaisesRegex(ValueError, "изменился во время подтверждения"):
            self.workspace.delete_entry(lowercase_file.name, replace_before_confirm)
        self.assertEqual(original_location.read_bytes(), b"original")
        self.assertEqual(lowercase_file.read_bytes(), b"replacement")

        confirmation.reset_mock()
        self.assertTrue(self.workspace.delete_entry(lowercase_file.name, confirmation))
        confirmation.assert_called_once_with(lowercase_file, False)
        self.assertFalse(lowercase_file.exists())
        self.assertEqual(original_location.read_bytes(), b"original")

    def test_existing_names_are_preserved_on_conflict(self):
        notes = self.root / "Заметки.txt"
        notes.write_bytes(b"original")
        documents = self.root / "Документы"
        documents.mkdir()
        (documents / "Вложенный.txt").touch()
        another_file = self.root / "Ещё один файл.txt"
        another_file.touch()

        archive = self.root / "Архив"
        archive.mkdir()
        existing_file = archive / notes.name
        existing_file.write_bytes(b"keep")
        existing_directory = archive / documents.name
        existing_directory.mkdir()
        outside_file = self.base / "Несуществующий файл.txt"
        dangling_link = archive / another_file.name
        dangling_link.symlink_to(outside_file)

        self.workspace.read_directory(archive)
        for create in (self.workspace.create_file, self.workspace.create_directory):
            for entry in (existing_file, existing_directory, dangling_link):
                with self.subTest(operation=create.__name__, name=entry.name), self.assertRaises(FileExistsError):
                    create(entry.name)

        if MOVE_SUPPORTED:
            for source, target in ((existing_file, dangling_link), (existing_directory, existing_file)):
                with self.subTest(operation="rename", target=target.name), self.assertRaises(FileExistsError):
                    self.workspace.rename_entry(source.name, target.name)

        self.workspace.read_directory(self.root)
        transfers = [self.workspace.copy_entry]
        if MOVE_SUPPORTED:
            transfers.append(self.workspace.move_entry)
        for transfer in transfers:
            for entry in (notes, documents, another_file):
                with self.subTest(operation=transfer.__name__, name=entry.name), self.assertRaises(FileExistsError):
                    transfer(entry.name, archive)
            with self.subTest(operation=transfer.__name__, destination="same"), self.assertRaises(FileExistsError):
                transfer(notes.name, self.root)

        self.assertEqual(existing_file.read_bytes(), b"keep")
        self.assertTrue(existing_directory.is_dir())
        self.assertEqual(list(existing_directory.iterdir()), [])
        self.assertTrue(dangling_link.is_symlink())
        self.assertFalse(outside_file.exists())
        self.assertEqual(notes.read_bytes(), b"original")
        self.assertTrue((documents / "Вложенный.txt").is_file())
        self.assertTrue(another_file.is_file())

    def test_rejects_locations_outside_workspace_and_inside_source(self):
        outside = self.base / "Соседняя папка"
        outside.mkdir()
        link = self.root / "Ссылка"
        link.symlink_to(outside, target_is_directory=True)
        notes = self.root / "Заметки.txt"
        notes.touch()
        documents = self.root / "Документы"
        nested = documents / "Черновики"
        nested.mkdir(parents=True)
        self.assertIn(FileEntry(link.name, "link"), self.workspace.read_directory())

        for directory in (self.root / "..", outside, link):
            with self.subTest(directory=directory), self.assertRaises(PermissionError):
                self.workspace.read_directory(directory)
            self.assertEqual(self.workspace.current, self.root)

        for transfer in (self.workspace.copy_entry, self.workspace.move_entry):
            for directory in (outside, link):
                with self.subTest(operation=transfer.__name__, directory=directory), self.assertRaises(PermissionError):
                    transfer(notes.name, directory)
            for directory in (documents, nested):
                with self.subTest(operation=transfer.__name__, directory=directory), self.assertRaises(ValueError):
                    transfer(documents.name, directory)
        self.assertTrue(notes.is_file())
        self.assertEqual(list(documents.iterdir()), [nested])
        self.assertEqual(list(nested.iterdir()), [])
        with self.assertRaises(ValueError):
            self.workspace.file_properties(link.name)
        with self.assertRaises(ValueError):
            self.workspace.rename_entry(link.name, "Другая ссылка")
        confirmation = Mock(return_value=True)
        with self.assertRaises(ValueError):
            self.workspace.delete_entry(link.name, confirmation)
        confirmation.assert_not_called()
        self.assertTrue(link.is_symlink())

        properties = self.workspace.file_properties(notes.name)
        if MOVE_SUPPORTED:
            notes.rename(notes.with_name("Старая заметка.txt"))
            outside_file = self.base / "Личный файл.txt"
            outside_file.touch()
            outside_file.chmod(0o600)
            notes.symlink_to(outside_file)
            with self.assertRaisesRegex(ValueError, "Файл изменился"):
                self.workspace.set_read_only(properties, True)
            self.assertEqual(S_IMODE(outside_file.stat().st_mode), 0o600)

        current = self.root / "Текущая папка"
        current.mkdir()
        self.workspace.read_directory(current)
        current.rmdir()
        current.symlink_to(outside, target_is_directory=True)

        for create in (self.workspace.create_file, self.workspace.create_directory):
            with self.subTest(operation=create.__name__), self.assertRaises(PermissionError):
                create("Новый объект")
        with self.assertRaises(PermissionError):
            self.workspace.rename_entry(notes.name, "Новое имя.txt")
        with self.assertRaises(PermissionError):
            self.workspace.delete_entry(notes.name, confirmation)
        with self.assertRaises(PermissionError):
            self.workspace.file_properties(notes.name)
        with self.assertRaises(PermissionError):
            self.workspace.set_read_only(properties, True)
        confirmation.assert_not_called()
        self.assertEqual(list(outside.iterdir()), [])
