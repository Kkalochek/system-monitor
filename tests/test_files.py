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
