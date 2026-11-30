import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambda"))

from alerts.service import OFFLINE, AlertConfig, AlertService


def device(**overrides):
    value = {
        "device_id": "device-1",
        "window_id": "w-device-1-20261129T110000Z-0001",
        "window_end": "2026-11-29T11:00:00Z",
        "updated_at": "2026-11-29T11:00:00Z",
        "prediction": {
            "status": "estimated",
            "room": "301",
            "point": 1,
            "zone": "interior",
            "confidence": 0.9,
        },
    }
    value.update(overrides)
    return value


class FakeStore:
    def __init__(self, devices):
        self.devices = devices
        self.claimed = set()
        self.claim_calls = []
        self.released = []

    def claim(self, key, now, ttl_seconds):
        self.claim_calls.append((key, now, ttl_seconds))
        if key in self.claimed:
            return False
        self.claimed.add(key)
        return True

    def release(self, key):
        self.released.append(key)
        self.claimed.discard(key)

    def scan_devices(self):
        return self.devices


class FakeNotifier:
    def __init__(self):
        self.published = []
        self.fail_rules = set()

    def publish(self, alert):
        if alert.rule in self.fail_rules:
            raise RuntimeError("sns unavailable")
        self.published.append(alert)


class OfflineAlertTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
        self.devices = [device()]
        self.store = FakeStore(self.devices)
        self.notifier = FakeNotifier()
        self.service = AlertService(
            self.store,
            self.notifier,
            AlertConfig(
                confidence_threshold=0.5,
                allowed_zones=frozenset({"interior"}),
                cooldown_seconds=300,
                offline_threshold_seconds=600,
            ),
            clock=lambda: self.now,
        )

    def test_stale_device_publishes_offline_alert(self):
        result = self.service.handle_offline(self.devices)

        self.assertEqual(result.scanned, 1)
        self.assertEqual(result.published, 1)
        self.assertEqual(len(self.notifier.published), 1)
        self.assertEqual(self.notifier.published[0].rule, OFFLINE)
        self.assertEqual(
            self.notifier.published[0].key,
            "device-1#offline",
        )
        self.assertIn("device-1#offline", self.store.claimed)

    def test_recent_device_is_skipped(self):
        self.devices[0]["updated_at"] = "2026-11-29T11:59:30Z"

        result = self.service.handle_offline(self.devices)

        self.assertEqual(result.published, 0)
        self.assertEqual(result.skipped, 1)

    def test_missing_updated_at_is_skipped(self):
        del self.devices[0]["updated_at"]

        result = self.service.handle_offline(self.devices)

        self.assertEqual(result.published, 0)
        self.assertEqual(result.skipped, 1)

    def test_invalid_updated_at_is_skipped(self):
        self.devices[0]["updated_at"] = "not-a-timestamp"

        result = self.service.handle_offline(self.devices)

        self.assertEqual(result.published, 0)
        self.assertEqual(result.skipped, 1)

    def test_offline_cooldown_skips_second_scan(self):
        first = self.service.handle_offline(self.devices)
        second = self.service.handle_offline(self.devices)

        self.assertEqual(first.published, 1)
        self.assertEqual(second.published, 0)
        self.assertEqual(second.skipped, 1)
        self.assertEqual(len(self.notifier.published), 1)

    def test_offline_notifier_failure_releases_claim(self):
        self.notifier.fail_rules = {OFFLINE}

        result = self.service.handle_offline(self.devices)

        self.assertEqual(result.published, 0)
        self.assertEqual(
            self.store.released,
            ["device-1#offline"],
        )
        self.assertTrue(result.errors)

    def test_scan_offline_uses_store(self):
        result = self.service.scan_offline()

        self.assertEqual(result.scanned, 1)
        self.assertEqual(result.published, 1)


if __name__ == "__main__":
    unittest.main()
