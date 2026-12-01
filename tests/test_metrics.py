from unittest import TestCase

from system_monitor.metrics import Monitor, format_bytes, get_processes


class MetricsTests(TestCase):
    def test_collects_and_formats_resource_values(self):
        snapshot = Monitor().collect()
        self.assertTrue(snapshot.computer)
        self.assertIsNotNone(snapshot.collected_at.utcoffset())
        self.assertGreater(snapshot.memory_total, 0)
        self.assertEqual(snapshot.memory_used + snapshot.memory_available, snapshot.memory_total)
        self.assertTrue(0 <= snapshot.cpu_percent <= 100)
        self.assertTrue(0 <= snapshot.memory_percent <= 100)

        for size, expected in ((0, "0 Б"), (1024, "1.0 КиБ"), (None, "Недоступно")):
            with self.subTest(size=size):
                self.assertEqual(format_bytes(size), expected)

    def test_process_list_has_entries_with_numeric_pids(self):
        processes = get_processes()
        self.assertTrue(processes)
        self.assertEqual([process.pid for process in processes], sorted(process.pid for process in processes))
