from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from system_monitor.metrics import Disk, Process, Snapshot
from system_monitor.report import render_report, save_report


class ReportTests(TestCase):
    def setUp(self):
        self.snapshot = Snapshot(
            collected_at=datetime(2026, 11, 25, 10, 15, tzinfo=timezone.utc),
            computer="test-computer",
            os_name="Test OS",
            cpu_model="Test CPU",
            logical_cores=8,
            physical_cores=4,
            cpu_percent=42.5,
            memory_total=1024**3,
            memory_used=512 * 1024**2,
            memory_available=512 * 1024**2,
            memory_percent=50,
            disks=(Disk("/test", "test-disk", 1000, 900, 100, 90),),
        )

    def test_report_contains_metrics_disks_and_running_processes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "отчёт.html"
            save_report(path, self.snapshot, [Process(42, "test-process", 1024)])
            html = path.read_text(encoding="utf-8")
        for value in ("Test CPU", "42.5 %", "50.0 %", "test-disk", "90.0 %", "test-process", "1.0 КиБ"):
            with self.subTest(value=value):
                self.assertIn(value, html)

    def test_report_escapes_names_as_plain_text(self):
        html = render_report(self.snapshot, [Process(42, "<test & process>", None)])
        self.assertIn("&lt;test &amp; process&gt;", html)
        self.assertNotIn("<test & process>", html)
        self.assertIn("Недоступно", html)

    def test_no_processes_produces_message(self):
        self.assertIn("Нет доступных данных", render_report(self.snapshot, []))

    def test_invalid_extension_does_not_create_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "report.txt"
            with self.assertRaisesRegex(ValueError, r"расширение \.html"):
                save_report(path, self.snapshot, [])
            self.assertFalse(path.exists())

    def test_missing_output_folder_produces_error(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing" / "report.html"
            with self.assertRaises(FileNotFoundError):
                save_report(path, self.snapshot, [])

    def test_failed_write_preserves_destination_and_removes_temporary_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "directory.html"
            path.mkdir()
            with self.assertRaises(OSError):
                save_report(path, self.snapshot, [])
            self.assertEqual(list(Path(directory).iterdir()), [path])
