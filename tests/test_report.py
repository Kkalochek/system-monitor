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

    def test_saves_report_with_metrics_disks_and_processes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "отчёт.html"
            processes = [Process(42, "test-process", 1024), Process(43, "<test & process>", None)]
            save_report(path, self.snapshot, processes)
            html = path.read_text(encoding="utf-8")
        for value in ("Test CPU", "42.5 %", "50.0 %", "test-disk", "90.0 %", "test-process", "1.0 КиБ"):
            with self.subTest(value=value):
                self.assertIn(value, html)
        self.assertIn("&lt;test &amp; process&gt;", html)
        self.assertNotIn("<test & process>", html)
        self.assertIn("Недоступно", html)
        self.assertIn("Нет доступных данных", render_report(self.snapshot, []))

    def test_failed_saves_preserve_destination_and_leave_no_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            existing = root / "directory.html"
            existing.mkdir()

            with self.subTest(path="report.txt"), self.assertRaisesRegex(ValueError, r"расширение \.html"):
                save_report(root / "report.txt", self.snapshot, [])

            with self.subTest(path="missing/report.html"), self.assertRaises(FileNotFoundError):
                save_report(root / "missing" / "report.html", self.snapshot, [])

            with self.subTest(path=existing.name), self.assertRaises(OSError):
                save_report(existing, self.snapshot, [])

            self.assertTrue(existing.is_dir())
            self.assertEqual(list(root.iterdir()), [existing])
