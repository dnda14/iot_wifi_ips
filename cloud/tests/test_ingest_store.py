import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambda"))

from ingest.store import DynamoIngestStore


class ConditionalError(Exception):
    def __init__(self):
        super().__init__("conditional check failed")
        self.response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeWindowsTable:
    def __init__(self):
        self.item = None
        self.put_calls = []
        self.get_calls = []
        self.put_error = None

    def get_item(self, **kwargs):
        self.get_calls.append(kwargs)
        return {"Item": self.item} if self.item is not None else {}

    def put_item(self, **kwargs):
        self.put_calls.append(kwargs)
        if self.put_error is not None:
            raise self.put_error
        self.item = kwargs["Item"]
        return {}


class FakeDevicesTable:
    def __init__(self):
        self.calls = []
        self.error = None

    def update_item(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return {}


def window_payload():
    return {
        "window_id": "w-1",
        "device_id": "device-1",
        "session_id": "session-1",
        "window_start": "2026-11-29T11:59:45Z",
        "window_end": "2026-11-29T12:00:00Z",
        "model_version": "knn-v1",
        "fingerprint_version": "v1",
        "prediction": {
            "status": "estimated",
            "room": "301",
            "point": 1,
            "confidence": 0.75,
        },
    }


class DynamoIngestStoreTest(unittest.TestCase):
    def setUp(self):
        self.windows = FakeWindowsTable()
        self.devices = FakeDevicesTable()
        self.store = DynamoIngestStore(self.windows, self.devices)

    def test_get_uses_consistent_read(self):
        self.windows.item = {"window_id": "w-1"}
        self.assertEqual(self.store.get("w-1"), {"window_id": "w-1"})
        self.assertTrue(self.windows.get_calls[0]["ConsistentRead"])

    def test_get_returns_none_when_missing(self):
        self.assertIsNone(self.store.get("w-1"))

    def test_create_returns_true_and_sets_hash(self):
        created = self.store.create({"window_id": "w-1"}, "hash-1")
        self.assertTrue(created)
        call = self.windows.put_calls[0]
        self.assertEqual(call["Item"]["content_hash"], "hash-1")
        self.assertEqual(call["ConditionExpression"], "attribute_not_exists(#window_id)")

    def test_create_converts_floats_to_decimal(self):
        self.store.create(
            {"window_id": "w-1", "rssi_mean": -55.5, "readings": [{"std": 1.5}]},
            "hash-1",
        )
        item = self.windows.put_calls[0]["Item"]
        self.assertEqual(item["rssi_mean"], Decimal("-55.5"))
        self.assertEqual(item["readings"][0]["std"], Decimal("1.5"))

    def test_create_returns_false_on_conditional_failure(self):
        self.windows.put_error = ConditionalError()
        self.assertFalse(self.store.create({"window_id": "w-1"}, "hash-1"))

    def test_create_raises_other_errors(self):
        self.windows.put_error = RuntimeError("boom")
        with self.assertRaises(RuntimeError):
            self.store.create({"window_id": "w-1"}, "hash-1")

    def test_update_latest_sets_condition(self):
        self.store.update_latest(window_payload())
        call = self.devices.calls[0]
        self.assertIn("attribute_not_exists(#did) OR #we < :we", call["ConditionExpression"])
        self.assertEqual(call["ExpressionAttributeValues"][":we"], "2026-11-29T12:00:00Z")
        self.assertEqual(
            call["ExpressionAttributeValues"][":pred"]["confidence"],
            Decimal("0.75"),
        )
        self.assertEqual(call["Key"], {"device_id": "device-1"})

    def test_update_latest_ignores_conditional_failure(self):
        self.devices.error = ConditionalError()
        self.store.update_latest(window_payload())

    def test_update_latest_swallows_other_errors(self):
        self.devices.error = RuntimeError("boom")
        with self.assertLogs("ingest.store", level="ERROR"):
            self.store.update_latest(window_payload())


if __name__ == "__main__":
    unittest.main()
