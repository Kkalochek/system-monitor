import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from system_monitor.processes import ProcessManager


class ProcessTests(TestCase):
    def test_lists_starts_and_stops_only_owned_processes(self):
        manager = ProcessManager()
        processes, owned = manager.snapshot()
        self.assertTrue(processes)
        self.assertEqual([process.pid for process in processes], sorted(process.pid for process in processes))
        self.assertEqual(owned, set())
        with self.assertRaises(PermissionError):
            manager.stop(os.getpid())

        with TemporaryDirectory() as directory:
            script = Path(directory) / "test-process"
            script.write_text("#!/bin/sh\nexec /bin/sleep 20\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                manager.start(script)
            script.chmod(0o700)
            pid = manager.start(script)
            try:
                processes, owned = manager.snapshot()
                self.assertIn(pid, owned)
                self.assertIn(pid, {process.pid for process in processes})
            finally:
                manager.stop(pid)

        self.assertNotIn(pid, manager.snapshot()[1])
        with self.assertRaises(PermissionError):
            manager.stop(pid)
