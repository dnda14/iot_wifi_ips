import json
import tempfile
import unittest
from pathlib import Path

from fog.model_sync import ModelSync

B1 = "aa:bb:cc:dd:ee:01"
B2 = "aa:bb:cc:dd:ee:02"


def fingerprint_csv(room: str = "301") -> str:
    return (
        "salon,punto,zona,"
        f"{B1},{B2}\n"
        f"{room},1,interior,-50,-60\n"
        f"{room},2,interior,-55,-65\n"
    )


class ModelSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.root = Path(self.tempdir.name)
        self.fingerprints = self.root / "fingerprints"
        self.fingerprints.mkdir()
        self.cache = self.root / "cache"
        self.fallback = self.root / "fallback.csv"
        self.fallback.write_text(fingerprint_csv("302"), encoding="utf-8")
        self.latest_path = self.fingerprints / "latest.json"

    def write_version(self, version: str, room: str = "301") -> None:
        directory = self.fingerprints / version
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "fingerprint.csv").write_text(
            fingerprint_csv(room),
            encoding="utf-8",
        )

    def write_latest(self, payload: dict) -> None:
        self.latest_path.write_text(json.dumps(payload), encoding="utf-8")

    def make_sync(self, **kwargs) -> ModelSync:
        return ModelSync(self.cache, self.latest_path, **kwargs)

    def test_initial_fallback(self) -> None:
        sync = self.make_sync()
        fingerprint = sync.load_active(self.fallback)
        self.assertEqual(fingerprint.version, "v1")
        self.assertEqual(fingerprint.references[0].room, "302")

    def test_sync_with_key(self) -> None:
        self.write_version("v2")
        self.write_latest(
            {
                "version": "v2",
                "key": "fingerprints/v2/fingerprint.csv",
                "model": "knn-v1",
            }
        )
        sync = self.make_sync()
        sync.load_active(self.fallback)

        result = sync.sync()
        self.assertTrue(result.updated)
        self.assertEqual(result.version, "v2")
        self.assertIsNone(result.error)
        assert sync.current() is not None
        self.assertEqual(sync.current().version, "v2")
        self.assertEqual(sync.current().references[0].room, "301")
        self.assertTrue((self.cache / "active.csv").is_file())
        self.assertTrue((self.cache / "active.json").is_file())
        self.assertIsNone(sync.status()["last_error"])

        second = sync.sync()
        self.assertFalse(second.updated)
        self.assertEqual(second.version, "v2")

    def test_sync_with_csv_url(self) -> None:
        self.write_version("v3")
        self.write_latest(
            {
                "version": "v3",
                "csv_url": "v3/fingerprint.csv",
                "model": "knn-v1",
            }
        )
        sync = self.make_sync()
        sync.load_active(self.fallback)
        result = sync.sync()
        self.assertTrue(result.updated)
        assert sync.current() is not None
        self.assertEqual(sync.current().version, "v3")

    def test_invalid_csv_keeps_current(self) -> None:
        self.write_version("v2")
        self.write_latest(
            {
                "version": "v2",
                "key": "fingerprints/v2/fingerprint.csv",
                "model": "knn-v1",
            }
        )
        sync = self.make_sync()
        sync.load_active(self.fallback)
        self.assertTrue(sync.sync().updated)

        bad = self.fingerprints / "v4"
        bad.mkdir()
        (bad / "fingerprint.csv").write_text("salon,punto\n301,1\n", encoding="utf-8")
        self.write_latest(
            {
                "version": "v4",
                "key": "fingerprints/v4/fingerprint.csv",
                "model": "knn-v1",
            }
        )

        result = sync.sync()
        self.assertFalse(result.updated)
        self.assertIsNotNone(result.error)
        assert sync.current() is not None
        self.assertEqual(sync.current().version, "v2")
        self.assertIsNotNone(sync.status()["last_error"])

    def test_invalid_latest_keeps_current(self) -> None:
        self.write_version("v2")
        self.write_latest(
            {
                "version": "v2",
                "key": "fingerprints/v2/fingerprint.csv",
                "model": "knn-v1",
            }
        )
        sync = self.make_sync()
        sync.load_active(self.fallback)
        self.assertTrue(sync.sync().updated)

        self.latest_path.write_text("not-json", encoding="utf-8")
        result = sync.sync()
        self.assertFalse(result.updated)
        self.assertIsNotNone(result.error)
        assert sync.current() is not None
        self.assertEqual(sync.current().version, "v2")

    def test_missing_key_and_csv_url(self) -> None:
        self.write_latest({"version": "v5", "model": "knn-v1"})
        sync = self.make_sync()
        sync.load_active(self.fallback)
        result = sync.sync()
        self.assertFalse(result.updated)
        self.assertIsNotNone(result.error)

    def test_load_active_uses_cache(self) -> None:
        self.write_version("v2")
        self.write_latest(
            {
                "version": "v2",
                "key": "fingerprints/v2/fingerprint.csv",
                "model": "knn-v1",
            }
        )
        sync = self.make_sync()
        sync.load_active(self.fallback)
        self.assertTrue(sync.sync().updated)

        reopened = self.make_sync()
        fingerprint = reopened.load_active(self.fallback)
        self.assertEqual(fingerprint.version, "v2")
        self.assertEqual(fingerprint.references[0].room, "301")
        self.assertIsNone(reopened.status()["last_error"])

    def test_corrupt_cache_falls_back(self) -> None:
        self.cache.mkdir(parents=True, exist_ok=True)
        (self.cache / "active.csv").write_text("broken", encoding="utf-8")
        (self.cache / "active.json").write_text("{}", encoding="utf-8")

        sync = self.make_sync()
        fingerprint = sync.load_active(self.fallback)
        self.assertEqual(fingerprint.version, "v1")
        self.assertEqual(fingerprint.references[0].room, "302")
        self.assertIsNotNone(sync.status()["last_error"])

    def test_model_change_is_an_update(self) -> None:
        self.write_version("v2")
        self.write_latest(
            {
                "version": "v2",
                "key": "fingerprints/v2/fingerprint.csv",
                "model": "knn-v1",
            }
        )
        sync = self.make_sync()
        sync.load_active(self.fallback)
        self.assertTrue(sync.sync().updated)

        self.write_latest(
            {
                "version": "v2",
                "key": "fingerprints/v2/fingerprint.csv",
                "model": "knn-v2",
            }
        )
        result = sync.sync()
        self.assertTrue(result.updated)
        assert sync.current() is not None
        self.assertEqual(sync.current().model, "knn-v2")

    def test_injected_fetcher(self) -> None:
        latest_url = "https://example.test/fingerprints/latest.json"
        csv_url = "https://example.test/fingerprints/v2/fingerprint.csv"
        payloads = {
            latest_url: json.dumps(
                {
                    "version": "v2",
                    "key": "fingerprints/v2/fingerprint.csv",
                    "model": "knn-v1",
                }
            ).encode("utf-8"),
            csv_url: fingerprint_csv().encode("utf-8"),
        }
        sync = ModelSync(
            self.cache,
            latest_url,
            fetch=lambda url: payloads[url],
        )
        sync.load_active(self.fallback)
        result = sync.sync()
        self.assertTrue(result.updated)
        assert sync.current() is not None
        self.assertEqual(sync.current().version, "v2")


if __name__ == "__main__":
    unittest.main()
