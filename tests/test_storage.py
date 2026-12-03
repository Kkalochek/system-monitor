from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from system_monitor.metrics import Snapshot
from system_monitor.storage import Database, Settings, history_bounds, record_operation, utc_timestamp


class StorageTests(TestCase):
    def test_persists_settings_samples_and_events_and_clears_history(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "data.sqlite3"
            database = Database(path)
            self.assertEqual(database.load_settings(), Settings())
            settings = Settings.from_form(directory, "3", "7", "8090", True)
            database.save_settings(settings)
            with self.assertRaises(ValueError):
                Settings.from_form("", "3", "7", "65536")
            with self.assertRaises(ValueError):
                history_bounds("2026-01-03", "2026-01-02")

            earlier = datetime(2026, 1, 1, tzinfo=timezone.utc)
            later = datetime(2026, 1, 2, tzinfo=timezone.utc)
            for recorded_at in (earlier, later):
                database.add_sample(Snapshot(
                    recorded_at, "monitor-test", "Test OS", None, 4, 2, 25.0, 100, 40, 60, 40.0, (),
                ))
            record_operation(database.add_event, "Файлы", "Создание", "Черновик", lambda: True)
            with self.assertRaises(FileNotFoundError):
                def fail():
                    raise FileNotFoundError("Не найден")
                record_operation(database.add_event, "Файлы", "Копирование", "Черновик", fail)
            record_operation(database.add_event, "Файлы", "Удаление", "Черновик", lambda: False)

            reopened = Database(path)
            self.assertEqual(reopened.load_settings(), settings)
            self.assertEqual(len(reopened.history()), 2)
            self.assertEqual(reopened.history(utc_timestamp(earlier), utc_timestamp(later)), [
                (utc_timestamp(earlier), 25.0, 40.0)
            ])
            self.assertEqual([row[-1] for row in reopened.events()], ["Отменено", "Ошибка", "Успешно"])
            reopened.clear_history()
            reopened.clear_events()
            self.assertEqual(reopened.history(), [])
            self.assertEqual(reopened.events(), [])
            self.assertEqual(reopened.load_settings(), settings)
