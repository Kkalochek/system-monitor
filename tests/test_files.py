from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from system_monitor.files import FileEntry, FileWorkspace


class FileWorkspaceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.root = self.base / "Рабочая папка"
        self.root.mkdir()
        self.workspace = FileWorkspace(self.root)

    def test_lists_directories_before_files(self):
        (self.root / "Z папка").mkdir()
        (self.root / "a.txt").touch()
        (self.root / "B.txt").touch()

        self.assertEqual(self.workspace.read_directory(), [
            FileEntry("Z папка", "directory"),
            FileEntry("a.txt", "file"),
            FileEntry("B.txt", "file"),
        ])

    def test_navigates_to_empty_child_and_back(self):
        child = self.root / "Документы"
        child.mkdir()

        self.assertEqual(self.workspace.read_directory(child), [])
        self.assertEqual(self.workspace.current, child)
        self.assertEqual(self.workspace.read_directory(child.parent), [FileEntry("Документы", "directory")])
        self.assertEqual(self.workspace.current, self.root)

    def test_rejects_parent_outside_workspace(self):
        with self.assertRaises(PermissionError):
            self.workspace.read_directory(self.root / "..")

        self.assertEqual(self.workspace.current, self.root)

    def test_rejects_symlink_to_directory_outside_workspace(self):
        link = self.root / "Ссылка"
        link.symlink_to(self.base, target_is_directory=True)

        self.assertEqual(self.workspace.read_directory(), [FileEntry("Ссылка", "link")])
        with self.assertRaises(PermissionError):
            self.workspace.read_directory(link)

        self.assertEqual(self.workspace.current, self.root)

    def test_failed_navigation_keeps_current_directory(self):
        child = self.root / "Подпапка"
        child.mkdir()
        self.workspace.read_directory(child)

        with self.assertRaises(FileNotFoundError):
            self.workspace.read_directory(child / "Нет такой папки")

        self.assertEqual(self.workspace.current, child)

    def test_creates_empty_file_in_working_directory(self):
        path = self.workspace.create_file("Заметки.txt")

        self.assertEqual(path, self.root / "Заметки.txt")
        self.assertEqual(path.read_bytes(), b"")
        self.assertEqual(self.workspace.read_directory(), [FileEntry("Заметки.txt", "file")])

    def test_creates_directory_inside_current_subdirectory(self):
        child = self.root / "Документы"
        child.mkdir()
        self.workspace.read_directory(child)

        path = self.workspace.create_directory("Новая папка")

        self.assertEqual(path, child / "Новая папка")
        self.assertEqual(self.workspace.current, child)
        self.assertEqual(self.workspace.read_directory(), [FileEntry("Новая папка", "directory")])

    def test_creation_preserves_existing_file_and_directory(self):
        file = self.root / "Заметки.txt"
        file.write_bytes(b"keep this content")
        directory = self.root / "Документы"
        directory.mkdir()

        for create in (self.workspace.create_file, self.workspace.create_directory):
            for path in (file, directory):
                with self.subTest(operation=create.__name__, name=path.name):
                    with self.assertRaises(FileExistsError):
                        create(path.name)

        self.assertEqual(file.read_bytes(), b"keep this content")
        self.assertTrue(directory.is_dir())

    def test_creation_rejects_invalid_names(self):
        for create in (self.workspace.create_file, self.workspace.create_directory):
            for name in ("", "  ", ".", "..", "../Вне папки", "folder/file", "folder\\file", "a\x00b"):
                with self.subTest(operation=create.__name__, name=name):
                    with self.assertRaises(ValueError):
                        create(name)

        self.assertEqual(list(self.root.iterdir()), [])
        self.assertFalse((self.base / "Вне папки").exists())

    def test_creation_treats_dangling_symlink_as_existing_name(self):
        target = self.base / "Вне папки"
        link = self.root / "Ссылка"
        link.symlink_to(target)

        for create in (self.workspace.create_file, self.workspace.create_directory):
            with self.subTest(operation=create.__name__):
                with self.assertRaises(FileExistsError):
                    create(link.name)

        self.assertTrue(link.is_symlink())
        self.assertFalse(target.exists())

    def test_creation_rejects_current_directory_replaced_with_external_symlink(self):
        child = self.root / "Документы"
        child.mkdir()
        self.workspace.read_directory(child)
        child.rmdir()
        outside = self.base / "Соседняя папка"
        outside.mkdir()
        child.symlink_to(outside, target_is_directory=True)

        with self.assertRaises(PermissionError):
            self.workspace.create_file("Заметки.txt")
        with self.assertRaises(PermissionError):
            self.workspace.create_directory("Новая папка")

        self.assertEqual(list(outside.iterdir()), [])
