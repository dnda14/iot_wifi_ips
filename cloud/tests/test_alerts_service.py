import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambda"))

from alerts.service import (
    DEVICE_CONNECTED,
    LOW_CONFIDENCE,
    UNAUTHORIZED_ZONE,
    ZONE_ENTERED,
    AlertConfig,
    AlertService,
    evaluate_window,
)


def window(**overrides):
    value = {
        "window_id": "w-device-1-20261129T120000Z-0001",
        "device_id": "device-1",
        "session_id": "session-device-1-1",
        "window_start": "2026-11-29T11:59:45Z",
        "window_end": "2026-11-29T12:00:00Z",
        "model_version": "knn-v1",
        "fingerprint_version": "v1",
        "prediction": {
            "status": "estimated",
            "room": "301",
            "point": 1,
            "zone": "interior",
            "confidence": 0.9,
        },
        "readings_agg": [
            {
                "bssid": "30:b5:c2:ef:3e:f0",
                "rssi_mean": -55.0,
                "rssi_std": 1.5,
                "samples": 3,
            },
            {
                "bssid": "70:0b:01:ef:f6:26",
                "rssi_mean": -62.0,
                "rssi_std": 1.0,
                "samples": 2,
            },
        ],
    }
    value.update(overrides)
    return value


def record(value, sequence="1", event_name="INSERT"):
    return {
        "eventName": event_name,
        "dynamodb": {
            "SequenceNumber": sequence,
            "NewImage": value,
        },
    }


class FakeStore:
    def __init__(self):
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
        return []


class FakeNotifier:
    def __init__(self):
        self.published = []
        self.fail_rules = set()

    def publish(self, alert):
        if alert.rule in self.fail_rules:
            raise RuntimeError("sns unavailable")
        self.published.append(alert)


class AlertEvaluationTest(unittest.TestCase):
    def test_high_confidence_interior_has_no_alerts(self):
        self.assertEqual(evaluate_window(window()), [])

    def test_low_confidence_triggers_alert(self):
        value = window()
        value["prediction"]["confidence"] = 0.3

        alerts = evaluate_window(value)

        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].rule, LOW_CONFIDENCE)
        self.assertEqual(alerts[0].key, "device-1#low_confidence")
        self.assertIn("0.30", alerts[0].message)

    def test_unauthorized_zone_triggers_alert(self):
        value = window()
        value["prediction"]["zone"] = "pasillo"
        value["prediction"]["point"] = 10

        alerts = evaluate_window(value)

        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].rule, UNAUTHORIZED_ZONE)
        self.assertEqual(alerts[0].zone, "pasillo")

    def test_both_rules_can_fire(self):
        value = window()
        value["prediction"]["confidence"] = 0.2
        value["prediction"]["zone"] = "pasillo"

        alerts = evaluate_window(value)

        self.assertEqual(
            {alert.rule for alert in alerts},
            {LOW_CONFIDENCE, UNAUTHORIZED_ZONE},
        )

    def test_unknown_prediction_is_ignored(self):
        value = window()
        value["prediction"] = {
            "status": "unknown",
            "room": None,
            "point": None,
            "zone": None,
            "confidence": None,
        }

        self.assertEqual(evaluate_window(value), [])

    def test_missing_prediction_is_ignored(self):
        value = window()
        del value["prediction"]

        self.assertEqual(evaluate_window(value), [])

    def test_device_connected_alert(self):
        config = AlertConfig(notify_on_connect=True, notify_on_low_confidence=False, notify_on_unauthorized_zone=False)
        alerts = evaluate_window(window(), config=config)

        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].rule, DEVICE_CONNECTED)
        self.assertEqual(alerts[0].key, "device-1#device_connected")
        self.assertIn("conectado", alerts[0].message)

    def test_zone_entered_alert(self):
        config = AlertConfig(notify_on_zone_entered=True, notify_on_low_confidence=False, notify_on_unauthorized_zone=False)
        alerts = evaluate_window(window(), config=config)

        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].rule, ZONE_ENTERED)
        self.assertEqual(alerts[0].key, "device-1#zone_entered#interior")
        self.assertIn("ingresó a la zona 'interior'", alerts[0].message)


class AlertServiceTest(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.notifier = FakeNotifier()
        self.now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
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

    def test_stream_high_confidence_does_not_publish(self):
        result = self.service.handle_stream(
            {"Records": [record(window())]},
        )

        self.assertEqual(result.processed, 1)
        self.assertEqual(result.published, 0)
        self.assertEqual(result.failures, ())
        self.assertEqual(self.notifier.published, [])

    def test_stream_publishes_low_confidence(self):
        value = window()
        value["prediction"]["confidence"] = 0.3

        result = self.service.handle_stream(
            {"Records": [record(value)]},
        )

        self.assertEqual(result.published, 1)
        self.assertEqual(len(self.notifier.published), 1)
        self.assertIn("device-1#low_confidence", self.store.claimed)

    def test_stream_cooldown_skips_second_window(self):
        value = window()
        value["prediction"]["confidence"] = 0.3
        event = {
            "Records": [
                record(value, sequence="1"),
                record(value, sequence="2"),
            ]
        }

        result = self.service.handle_stream(event)

        self.assertEqual(result.published, 1)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(len(self.notifier.published), 1)

    def test_stream_publishes_both_rules(self):
        value = window()
        value["prediction"]["confidence"] = 0.2
        value["prediction"]["zone"] = "pasillo"

        result = self.service.handle_stream(
            {"Records": [record(value)]},
        )

        self.assertEqual(result.published, 2)
        self.assertEqual(
            {alert.rule for alert in self.notifier.published},
            {LOW_CONFIDENCE, UNAUTHORIZED_ZONE},
        )

    def test_stream_skips_remove_records(self):
        result = self.service.handle_stream(
            {"Records": [record(window(), event_name="REMOVE")]},
        )

        self.assertEqual(result.published, 0)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(self.notifier.published, [])

    def test_stream_notifier_failure_releases_and_retries(self):
        value = window()
        value["prediction"]["confidence"] = 0.3
        self.notifier.fail_rules = {LOW_CONFIDENCE}

        result = self.service.handle_stream(
            {"Records": [record(value, sequence="seq-1")]},
        )

        self.assertEqual(result.published, 0)
        self.assertEqual(result.failures, ("seq-1",))
        self.assertEqual(
            self.store.released,
            ["device-1#low_confidence"],
        )
        self.assertTrue(result.errors)

    def test_stream_uses_deserializer(self):
        called = []

        def deserialize(image):
            called.append(image)
            return image

        result = self.service.handle_stream(
            {"Records": [record(window())]},
            deserialize=deserialize,
        )

        self.assertEqual(result.processed, 1)
        self.assertEqual(len(called), 1)

    def test_stream_invalid_event_returns_error(self):
        result = self.service.handle_stream({})

        self.assertTrue(result.errors)

    def test_stream_publishes_device_connected_and_cooldown(self):
        service = AlertService(
            self.store,
            self.notifier,
            AlertConfig(
                notify_on_connect=True,
                notify_on_low_confidence=False,
                notify_on_unauthorized_zone=False,
                cooldown_seconds=300,
            ),
            clock=lambda: self.now,
        )
        val = window()
        event = {
            "Records": [
                record(val, sequence="1"),
                record(val, sequence="2"),
            ]
        }
        result = service.handle_stream(event)
        self.assertEqual(result.published, 1)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(self.notifier.published[0].rule, DEVICE_CONNECTED)
        self.assertIn("device-1#device_connected", self.store.claimed)

    def test_stream_publishes_zone_transition(self):
        service = AlertService(
            self.store,
            self.notifier,
            AlertConfig(
                notify_on_zone_entered=True,
                notify_on_low_confidence=False,
                notify_on_unauthorized_zone=False,
                cooldown_seconds=300,
            ),
            clock=lambda: self.now,
        )
        val1 = window()
        val1["prediction"]["zone"] = "interior"
        val2 = window()
        val2["prediction"]["zone"] = "laboratorio"
        event = {
            "Records": [
                record(val1, sequence="1"),
                record(val2, sequence="2"),
            ]
        }
        result = service.handle_stream(event)
        self.assertEqual(result.published, 2)
        rules = [alert.rule for alert in self.notifier.published]
        self.assertEqual(rules, [ZONE_ENTERED, ZONE_ENTERED])
        self.assertIn("device-1#zone_entered#interior", self.store.claimed)
        self.assertIn("device-1#zone_entered#laboratorio", self.store.claimed)


if __name__ == "__main__":
    unittest.main()
