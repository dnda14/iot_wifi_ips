import hashlib
import unittest

from shared.ips_core import (
    canonical_json,
    content_hash,
    idempotency_decision,
)


class CanonicalJsonTests(unittest.TestCase):
    def test_sorts_keys(self) -> None:
        self.assertEqual(canonical_json({"b": 1, "a": 2}), '{"a":2,"b":1}')

    def test_preserves_unicode(self) -> None:
        self.assertEqual(canonical_json({"ñ": "á"}), '{"ñ":"á"}')

    def test_rejects_nan(self) -> None:
        with self.assertRaises(ValueError):
            canonical_json({"value": float("nan")})


class ContentHashTests(unittest.TestCase):
    def test_stable_across_key_order(self) -> None:
        first = content_hash({"a": 1, "b": [1, 2]})
        second = content_hash({"b": [1, 2], "a": 1})
        self.assertEqual(first, second)

    def test_changes_with_content(self) -> None:
        self.assertNotEqual(
            content_hash({"a": 1}),
            content_hash({"a": 2}),
        )

    def test_known_value(self) -> None:
        expected = hashlib.sha256(b'{"a":2,"b":1}').hexdigest()
        self.assertEqual(content_hash({"b": 1, "a": 2}), expected)


class DecisionTests(unittest.TestCase):
    def test_create(self) -> None:
        self.assertEqual(idempotency_decision(None, "abc"), "create")

    def test_duplicate(self) -> None:
        self.assertEqual(idempotency_decision("abc", "abc"), "duplicate")

    def test_conflict(self) -> None:
        self.assertEqual(idempotency_decision("abc", "def"), "conflict")


if __name__ == "__main__":
    unittest.main()
