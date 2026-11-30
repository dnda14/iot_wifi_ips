import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambda"))

from query.store import DynamoQueryStore


class FakeDevicesTable:
    def __init__(self):
        self.item = None
        self.scan_pages = []
        self.scan_calls = []
        self.get_calls = []

    def get_item(self, **kwargs):
        self.get_calls.append(kwargs)
        return {"Item": self.item} if self.item is not None else {}

    def scan(self, **kwargs):
        self.scan_calls.append(kwargs)
        return self.scan_pages.pop(0)


class FakeWindowsTable:
    def __init__(self):
        self.items = []
        self.query_calls = []

    def query(self, **kwargs):
        self.query_calls.append(kwargs)
        return {"Items": self.items[: kwargs["Limit"]]}


class DynamoQueryStoreTest(unittest.TestCase):
    def setUp(self):
        self.devices = FakeDevicesTable()
        self.windows = FakeWindowsTable()
        self.store = DynamoQueryStore(self.windows, self.devices)

    def test_list_devices_handles_pagination(self):
        self.devices.scan_pages = [
            {"Items": [{"device_id": "a"}], "LastEvaluatedKey": {"device_id": "a"}},
            {"Items": [{"device_id": "b"}]},
        ]
        items = self.store.list_devices()
        self.assertEqual([item["device_id"] for item in items], ["a", "b"])
        self.assertEqual(
            self.devices.scan_calls[1]["ExclusiveStartKey"],
            {"device_id": "a"},
        )

    def test_get_latest_uses_devices_table(self):
        self.devices.item = {"device_id": "a", "window_id": "w-1"}
        self.assertEqual(self.store.get_latest("a")["window_id"], "w-1")
        self.assertTrue(self.devices.get_calls[0]["ConsistentRead"])

    def test_get_latest_falls_back_to_history(self):
        self.windows.items = [{"window_id": "w-1"}]
        item = self.store.get_latest("a")
        self.assertEqual(item["window_id"], "w-1")
        self.assertEqual(
            self.windows.query_calls[0]["IndexName"],
            "device_id-window_start",
        )

    def test_get_latest_returns_none_when_no_history(self):
        self.assertIsNone(self.store.get_latest("a"))

    def test_get_history_queries_gsi_descending(self):
        self.windows.items = [{"window_id": "w-2"}, {"window_id": "w-1"}]
        items = self.store.get_history("a", 1)
        self.assertEqual(items, [{"window_id": "w-2"}])
        call = self.windows.query_calls[0]
        self.assertFalse(call["ScanIndexForward"])
        self.assertEqual(call["Limit"], 1)
        self.assertEqual(call["ExpressionAttributeValues"][":device_id"], "a")


if __name__ == "__main__":
    unittest.main()
