import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from system_monitor.files import FileEntry, FileWorkspace


class TemporaryWorkspaceTestCase(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.root = self.base / "Рабочая папка"
        self.root.mkdir()
        self.workspace = FileWorkspace(self.root)


class FileWorkspaceTests(TemporaryWorkspaceTestCase):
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

    def test_copies_selected_file_from_current_directory(self):
        source_folder = self.root / "Документы"
        source_folder.mkdir()
        source = source_folder / "Заметки.txt"
        source.write_bytes(b"original")
        self.workspace.read_directory(source_folder)

        copy = self.workspace.copy_entry(source.name, self.root)

        self.assertEqual(copy, self.root / source.name)
        self.assertEqual(copy.read_bytes(), b"original")
        self.assertEqual(source.read_bytes(), b"original")
        self.assertEqual(self.workspace.current, source_folder)

    def test_copies_folder_with_nested_files(self):
        source = self.root / "Документы"
        nested = source / "Черновики"
        nested.mkdir(parents=True)
        (nested / "Заметки.txt").write_bytes(b"notes")
        (source / "Пустая папка").mkdir()
        destination = self.root / "Копии"
        destination.mkdir()

        copy = self.workspace.copy_entry(source.name, destination)

        self.assertEqual((copy / nested.name / "Заметки.txt").read_bytes(), b"notes")
        self.assertTrue((copy / "Пустая папка").is_dir())
        self.assertTrue(source.is_dir())

    def test_copy_preserves_existing_destination_entries(self):
        source = self.root / "Заметки.txt"
        source.write_bytes(b"source")
        folder = self.root / "Документы"
        folder.mkdir()
        destination = self.root / "Копии"
        destination.mkdir()
        existing = destination / source.name
        existing.write_bytes(b"keep")
        existing_folder = destination / folder.name
        existing_folder.mkdir()
        (existing_folder / "Файл.txt").write_bytes(b"keep too")

        for entry in (source, folder):
            with self.subTest(name=entry.name), self.assertRaises(FileExistsError):
                self.workspace.copy_entry(entry.name, destination)

        self.assertEqual(existing.read_bytes(), b"keep")
        self.assertEqual((existing_folder / "Файл.txt").read_bytes(), b"keep too")

    def test_copy_rejects_external_destination_and_link(self):
        source = self.root / "Заметки.txt"
        source.touch()
        outside = self.base / "Соседняя папка"
        outside.mkdir()
        link = self.root / "Ссылка"
        link.symlink_to(outside, target_is_directory=True)

        for destination in (outside, link):
            with self.subTest(destination=destination), self.assertRaises(PermissionError):
                self.workspace.copy_entry(source.name, destination)

        self.assertEqual(list(outside.iterdir()), [])

    def test_copy_rejects_copying_folder_into_itself(self):
        source = self.root / "Документы"
        child = source / "Черновики"
        child.mkdir(parents=True)

        for destination in (source, child):
            with self.subTest(destination=destination), self.assertRaises(ValueError):
                self.workspace.copy_entry(source.name, destination)

        self.assertEqual(list(child.iterdir()), [])

    def test_copy_of_folder_with_symlink_leaves_no_partial_copy(self):
        source = self.root / "Документы"
        source.mkdir()
        outside = self.base / "Личный файл.txt"
        outside.write_bytes(b"private")
        link = source / "Ссылка"
        link.symlink_to(outside)
        destination = self.root / "Копии"
        destination.mkdir()

        with self.assertRaises(ValueError):
            self.workspace.copy_entry(source.name, destination)

        self.assertEqual(list(destination.iterdir()), [])
        self.assertTrue(link.is_symlink())
        self.assertEqual(outside.read_bytes(), b"private")


@unittest.skipUnless(hasattr(os, "O_NOFOLLOW_ANY"), "Требуется поддержка O_NOFOLLOW_ANY в macOS и Python")
class MoveEntryTests(TemporaryWorkspaceTestCase):
    def test_moves_file_from_current_directory_and_preserves_content(self):
        folder = self.root / "Документы"
        folder.mkdir()
        source = folder / "Заметки.txt"
        source.write_bytes(b"original")
        original_inode = source.stat().st_ino
        self.workspace.read_directory(folder)

        target = self.workspace.move_entry(source.name, self.root)

        self.assertEqual(target, self.root / source.name)
        self.assertEqual(target.read_bytes(), b"original")
        self.assertEqual(target.stat().st_ino, original_inode)
        self.assertFalse(source.exists())
        self.assertEqual(self.workspace.current, folder)

    def test_moves_folder_with_its_contents(self):
        source = self.root / "Документы"
        nested = source / "Черновики"
        nested.mkdir(parents=True)
        (nested / "Заметки.txt").write_bytes(b"notes")
        destination = self.root / "Архив"
        destination.mkdir()

        target = self.workspace.move_entry(source.name, destination)

        self.assertEqual(target, destination / source.name)
        self.assertEqual((target / nested.name / "Заметки.txt").read_bytes(), b"notes")
        self.assertFalse(source.exists())

    def test_move_keeps_both_entries_when_name_is_taken(self):
        source_file = self.root / "Заметки.txt"
        source_file.write_bytes(b"original")
        source_folder = self.root / "Документы"
        source_folder.mkdir()
        (source_folder / "Вложенный.txt").touch()
        destination = self.root / "Архив"
        destination.mkdir()
        existing_file = destination / source_file.name
        existing_file.write_bytes(b"keep")
        existing_folder = destination / source_folder.name
        existing_folder.mkdir()

        for source in (source_file, source_folder):
            with self.subTest(name=source.name), self.assertRaises(FileExistsError):
                self.workspace.move_entry(source.name, destination)

        self.assertEqual(source_file.read_bytes(), b"original")
        self.assertEqual(existing_file.read_bytes(), b"keep")
        self.assertTrue((source_folder / "Вложенный.txt").is_file())
        self.assertEqual(list(existing_folder.iterdir()), [])

    def test_move_treats_same_directory_and_dangling_destination_link_as_conflicts(self):
        source = self.root / "Заметки.txt"
        source.touch()
        destination = self.root / "Архив"
        destination.mkdir()
        link = destination / source.name
        link.symlink_to(destination / "Несуществующий файл.txt")

        for directory in (self.root, destination):
            with self.subTest(directory=directory), self.assertRaises(FileExistsError):
                self.workspace.move_entry(source.name, directory)

        self.assertTrue(source.is_file())
        self.assertTrue(link.is_symlink())

    def test_move_rejects_external_destination_and_links_to_it(self):
        source = self.root / "Заметки.txt"
        source.touch()
        outside = self.base / "Соседняя папка"
        outside.mkdir()
        link = self.root / "Ссылка"
        link.symlink_to(outside, target_is_directory=True)

        for destination in (outside, link):
            with self.subTest(destination=destination), self.assertRaises(PermissionError):
                self.workspace.move_entry(source.name, destination)

        self.assertTrue(source.is_file())
        self.assertEqual(list(outside.iterdir()), [])

    def test_move_rejects_moving_folder_into_itself(self):
        source = self.root / "Документы"
        child = source / "Черновики"
        child.mkdir(parents=True)

        for destination in (source, child):
            with self.subTest(destination=destination), self.assertRaises(ValueError):
                self.workspace.move_entry(source.name, destination)

        self.assertEqual(list(source.iterdir()), [child])
