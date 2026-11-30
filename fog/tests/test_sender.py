import tempfile
import unittest
from pathlib import Path

from fog.gateway import CloudSender
from fog.outbox import Outbox


class CloudSenderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.outbox = Outbox(Path(self.tempdir.name) / "fog.sqlite3")

    def enqueue(self, count: int = 1) -> None:
        for index in range(count):
            self.outbox.enqueue(
                f"w{index + 1}",
                {"n": index + 1},
                now=100,
            )

    def test_success_removes_items(self) -> None:
        self.enqueue(2)
        sender = CloudSender(
            self.outbox,
            "https://cloud.test",
            post=lambda body: 201,
        )
        result = sender.send_once(now=100)
        self.assertEqual(result, {"sent": 2, "failed": 0})
        self.assertEqual(len(self.outbox), 0)

    def test_204_is_success(self) -> None:
        self.enqueue(1)
        sender = CloudSender(
            self.outbox,
            "https://cloud.test",
            post=lambda body: 204,
        )
        self.assertEqual(
            sender.send_once(now=100),
            {"sent": 1, "failed": 0},
        )

    def test_conflict_counts_as_sent(self) -> None:
        self.enqueue(1)
        sender = CloudSender(
            self.outbox,
            "https://cloud.test",
            post=lambda body: 409,
        )
        self.assertEqual(
            sender.send_once(now=100),
            {"sent": 1, "failed": 0},
        )
        self.assertEqual(len(self.outbox), 0)

    def test_retry_after_server_error(self) -> None:
        self.enqueue(2)
        sender = CloudSender(
            self.outbox,
            "https://cloud.test",
            post=lambda body: 500,
        )
        self.assertEqual(
            sender.send_once(now=100),
            {"sent": 0, "failed": 2},
        )
        self.assertEqual(len(self.outbox), 2)
        item = self.outbox.get("w1")
        assert item is not None
        self.assertEqual(item.attempts, 1)
        self.assertEqual(item.next_attempt_at, 101)

        self.assertEqual(
            sender.send_once(now=100.5),
            {"sent": 0, "failed": 0},
        )
        self.assertEqual(
            sender.send_once(now=101),
            {"sent": 0, "failed": 2},
        )
        item = self.outbox.get("w1")
        assert item is not None
        self.assertEqual(item.attempts, 2)

    def test_exception_marks_failed(self) -> None:
        self.enqueue(1)

        def explode(body: str) -> int:
            raise RuntimeError("network down")

        sender = CloudSender(
            self.outbox,
            "https://cloud.test",
            post=explode,
        )
        self.assertEqual(
            sender.send_once(now=100),
            {"sent": 0, "failed": 1},
        )
        item = self.outbox.get("w1")
        assert item is not None
        self.assertEqual(item.attempts, 1)

    def test_forwards_canonical_payload(self) -> None:
        self.outbox.enqueue("w1", {"b": 2, "a": 1}, now=100)
        bodies: list[str] = []
        sender = CloudSender(
            self.outbox,
            "https://cloud.test",
            post=lambda body: bodies.append(body) or 201,
        )
        sender.send_once(now=100)
        self.assertEqual(bodies, ['{"a":1,"b":2}'])

    def test_limit(self) -> None:
        self.enqueue(3)
        sender = CloudSender(
            self.outbox,
            "https://cloud.test",
            post=lambda body: 201,
        )
        self.assertEqual(
            sender.send_once(now=100, limit=2),
            {"sent": 2, "failed": 0},
        )
        self.assertEqual(len(self.outbox), 1)


if __name__ == "__main__":
    unittest.main()
