import tempfile
import unittest
from pathlib import Path

from fog.outbox import Outbox


class OutboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.path = Path(self.tempdir.name) / "fog.sqlite3"
        self.outbox = Outbox(self.path)

    def test_enqueue_is_idempotent(self) -> None:
        self.assertTrue(self.outbox.enqueue("w1", {"a": 1}, now=100))
        self.assertFalse(self.outbox.enqueue("w1", {"a": 2}, now=101))
        self.assertEqual(len(self.outbox), 1)
        item = self.outbox.get("w1")
        assert item is not None
        self.assertEqual(item.payload_json, '{"a":1}')

    def test_due_respects_schedule(self) -> None:
        self.outbox.enqueue("w1", {"a": 1}, now=100)
        self.assertEqual(self.outbox.due(now=99), [])
        self.assertEqual(len(self.outbox.due(now=100)), 1)

    def test_mark_failed_applies_backoff(self) -> None:
        self.outbox.enqueue("w1", {"a": 1}, now=100)
        self.outbox.mark_failed("w1", "boom", now=100)
        item = self.outbox.get("w1")
        assert item is not None
        self.assertEqual(item.attempts, 1)
        self.assertEqual(item.next_attempt_at, 101)
        self.assertEqual(self.outbox.due(now=100.5), [])

        self.outbox.mark_failed("w1", "boom", now=101)
        item = self.outbox.get("w1")
        assert item is not None
        self.assertEqual(item.attempts, 2)
        self.assertEqual(item.next_attempt_at, 103)

    def test_max_delay_cap(self) -> None:
        outbox = Outbox(self.path, base_delay=10.0, max_delay=15.0)
        outbox.enqueue("w1", {"a": 1}, now=100)
        outbox.mark_failed("w1", "boom", now=100)
        item = outbox.get("w1")
        assert item is not None
        self.assertEqual(item.next_attempt_at, 110)
        outbox.mark_failed("w1", "boom", now=110)
        item = outbox.get("w1")
        assert item is not None
        self.assertEqual(item.next_attempt_at, 125)

    def test_mark_sent_removes_item(self) -> None:
        self.outbox.enqueue("w1", {"a": 1}, now=100)
        self.outbox.mark_sent("w1")
        self.assertEqual(len(self.outbox), 0)

    def test_missing_item_is_a_noop(self) -> None:
        self.outbox.mark_failed("missing", "boom", now=100)
        self.outbox.mark_sent("missing")
        self.assertEqual(len(self.outbox), 0)

    def test_persists_across_instances(self) -> None:
        self.outbox.enqueue("w1", {"a": 1}, now=100)
        reopened = Outbox(self.path)
        self.assertEqual(len(reopened), 1)
        item = reopened.get("w1")
        assert item is not None
        self.assertEqual(item.payload_json, '{"a":1}')

    def test_due_limit_and_order(self) -> None:
        self.outbox.enqueue("w2", {"n": 2}, now=101)
        self.outbox.enqueue("w1", {"n": 1}, now=100)
        self.outbox.enqueue("w3", {"n": 3}, now=100)
        items = self.outbox.due(now=200, limit=2)
        self.assertEqual([item.window_id for item in items], ["w1", "w3"])

    def test_creates_parent_directory(self) -> None:
        nested = Path(self.tempdir.name) / "a" / "b" / "outbox.sqlite3"
        outbox = Outbox(nested)
        outbox.enqueue("w1", {"a": 1}, now=100)
        self.assertTrue(nested.is_file())


if __name__ == "__main__":
    unittest.main()
