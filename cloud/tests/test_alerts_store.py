import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambda"))

from alerts.service import Alert
from alerts.store import DynamoAlertStore, SnsNotifier


class FakeAlertTable:
    def __init__(self):
        self.update_calls = []
        self.delete_calls = []
        self.update_error = None

    def update_item(self, **kwargs):
        self.update_calls.append(kwargs)
        if self.update_error is not None:
            raise self.update_error
        return {}

    def delete_item(self, **kwargs):
        self.delete_calls.append(kwargs)
        return {}


class FakeDevicesTable:
    def __init__(self):
        self.scan_pages = []
        self.scan_calls = []

    def scan(self, **kwargs):
        self.scan_calls.append(kwargs)
        return self.scan_pages.pop(0)


class FakeSnsClient:
    def __init__(self):
        self.publish_calls = []

    def publish(self, **kwargs):
        self.publish_calls.append(kwargs)
        return {"MessageId": "message-1"}


def alert(rule="low_confidence"):
    return Alert(
        rule=rule,
        device_id="device-1",
        window_id="w-1",
        room="301",
        point=1,
        zone="interior",
        confidence=0.3,
        detected_at="2026-11-29T12:00:00Z",
        message="Confianza baja.",
    )


class DynamoAlertStoreTest(unittest.TestCase):
    def setUp(self):
        self.alerts = FakeAlertTable()
        self.devices = FakeDevicesTable()
        self.store = DynamoAlertStore(self.alerts, self.devices)
        self.now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)

    def test_claim_sets_cooldown_values(self):
        claimed = self.store.claim("device-1#low_confidence", self.now, 300)

        self.assertTrue(claimed)
        call = self.alerts.update_calls[0]
        self.assertEqual(
            call["Key"],
            {"alert_key": "device-1#low_confidence"},
        )
        self.assertIn("attribute_not_exists", call["ConditionExpression"])
        self.assertEqual(
            call["ExpressionAttributeValues"][":now"],
            int(self.now.timestamp()),
        )
        self.assertEqual(
            call["ExpressionAttributeValues"][":exp"],
            int(self.now.timestamp()) + 300,
        )

    def test_claim_returns_false_on_conditional_failure(self):
        error = Exception("conditional")
        error.response = {
            "Error": {"Code": "ConditionalCheckFailedException"}
        }
        self.alerts.update_error = error

        self.assertFalse(
            self.store.claim("device-1#low_confidence", self.now, 300)
        )

    def test_claim_raises_other_errors(self):
        self.alerts.update_error = RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            self.store.claim("device-1#low_confidence", self.now, 300)

    def test_release_deletes_item(self):
        self.store.release("device-1#low_confidence")

        self.assertEqual(
            self.alerts.delete_calls[0]["Key"],
            {"alert_key": "device-1#low_confidence"},
        )

    def test_scan_devices_handles_pagination(self):
        self.devices.scan_pages = [
            {
                "Items": [{"device_id": "a"}],
                "LastEvaluatedKey": {"device_id": "a"},
            },
            {"Items": [{"device_id": "b"}]},
        ]

        items = self.store.scan_devices()

        self.assertEqual(
            [item["device_id"] for item in items],
            ["a", "b"],
        )
        self.assertEqual(
            self.devices.scan_calls[1]["ExclusiveStartKey"],
            {"device_id": "a"},
        )

    def test_scan_devices_requires_table(self):
        store = DynamoAlertStore(self.alerts)

        with self.assertRaises(RuntimeError):
            store.scan_devices()


class SnsNotifierTest(unittest.TestCase):
    def test_publish_serializes_alert(self):
        client = FakeSnsClient()
        notifier = SnsNotifier(client, "arn:aws:sns:us-east-1:1:alerts")

        notifier.publish(alert())

        call = client.publish_calls[0]
        self.assertEqual(
            call["TopicArn"],
            "arn:aws:sns:us-east-1:1:alerts",
        )
        self.assertLessEqual(len(call["Subject"]), 100)
        payload = json.loads(call["Message"])
        self.assertEqual(payload["rule"], "low_confidence")
        self.assertEqual(payload["device_id"], "device-1")
        self.assertEqual(payload["confidence"], 0.3)

    def test_topic_is_required(self):
        with self.assertRaises(ValueError):
            SnsNotifier(FakeSnsClient(), "")


if __name__ == "__main__":
    unittest.main()
