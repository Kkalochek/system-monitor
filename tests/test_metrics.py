import json
import time
from unittest import TestCase
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from system_monitor.api import StatusServer, status_payload
from system_monitor.metrics import Monitor, format_bytes


class MetricsTests(TestCase):
    def test_collects_formats_and_serves_resource_values(self):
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

        disk = snapshot.disks[0] if snapshot.disks else None
        payload = None
        server = StatusServer(lambda: payload, 0)
        base = f"http://127.0.0.1:{server.port}"
        try:
            deadline = time.monotonic() + 4
            while True:
                try:
                    with urlopen(f"{base}/api/health", timeout=1) as response:
                        self.assertEqual(json.load(response), {"status": "ok"})
                    break
                except URLError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.03)

            with self.assertRaises(HTTPError) as pending:
                urlopen(f"{base}/api/status", timeout=1)
            self.assertEqual(pending.exception.code, 503)
            pending.exception.close()

            payload = status_payload(snapshot, disk)
            with urlopen(f"{base}/api/status", timeout=1) as response:
                status = json.load(response)
            self.assertEqual(status["computerName"], snapshot.computer)
            self.assertEqual(status["cpu"]["usagePercent"], snapshot.cpu_percent)
            self.assertEqual(status["memory"]["usagePercent"], snapshot.memory_percent)
            self.assertEqual(status, payload)

            with self.assertRaises(HTTPError) as method:
                urlopen(Request(f"{base}/api/status", method="POST"), timeout=1)
            self.assertEqual(method.exception.code, 405)
            method.exception.close()
        finally:
            server.close()
