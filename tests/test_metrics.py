from unittest import TestCase

from system_monitor.metrics import Monitor, format_bytes, get_processes


class MetricsTests(TestCase):
    def test_collects_real_cpu_and_memory_values(self):
        snapshot = Monitor().collect()
        self.assertTrue(snapshot.computer)
        self.assertIsNotNone(snapshot.collected_at.utcoffset())
        self.assertGreater(snapshot.memory_total, 0)
        self.assertEqual(snapshot.memory_used + snapshot.memory_available, snapshot.memory_total)
        self.assertTrue(0 <= snapshot.cpu_percent <= 100)
        self.assertTrue(0 <= snapshot.memory_percent <= 100)

    def test_process_list_has_entries_with_numeric_pids(self):
        processes = get_processes()
        self.assertTrue(processes)
        self.assertEqual([process.pid for process in processes], sorted(process.pid for process in processes))

    def test_formats_sizes_and_missing_values(self):
        self.assertEqual(format_bytes(0), "0 Б")
        self.assertEqual(format_bytes(1024), "1.0 КиБ")
        self.assertEqual(format_bytes(None), "Недоступно")
