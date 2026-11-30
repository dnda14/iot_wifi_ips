import tempfile
import unittest
from pathlib import Path

from shared.ips_core import FingerprintError, load_fingerprint

ROOT = Path(__file__).resolve().parents[2]
FINGERPRINT = ROOT / "procesamiento" / "datos_entrada" / "fingerprint.csv"


class FingerprintLoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fingerprint = load_fingerprint(FINGERPRINT)

    def test_metadata(self) -> None:
        self.assertEqual(self.fingerprint.version, "v1")
        self.assertEqual(self.fingerprint.model, "knn-v1")
        self.assertEqual(self.fingerprint.source, str(FINGERPRINT))

    def test_reference_count(self) -> None:
        self.assertEqual(len(self.fingerprint.references), 35)

    def test_bssids(self) -> None:
        self.assertEqual(len(self.fingerprint.bssids), 7)
        self.assertIn("fc:5a:1d:7e:0e:48", self.fingerprint.bssids)

    def test_known_reference(self) -> None:
        reference = next(
            item
            for item in self.fingerprint.references
            if item.room == "301" and item.point == 1
        )
        self.assertEqual(reference.zone, "interior")
        self.assertEqual(reference.x, "1")
        self.assertEqual(reference.y, "12")
        self.assertEqual(reference.signals["30:b5:c2:ef:3e:f0"], -51.0)
        self.assertEqual(reference.signals["a4:88:73:40:a4:00"], -100.0)


class FingerprintErrorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.base = Path(self.tempdir.name)

    def write(self, content: str) -> Path:
        path = self.base / "fingerprint.csv"
        path.write_text(content, encoding="utf-8", newline="")
        return path

    def test_missing_file(self) -> None:
        with self.assertRaises(FingerprintError):
            load_fingerprint(self.base / "missing.csv")

    def test_empty_file(self) -> None:
        with self.assertRaises(FingerprintError):
            load_fingerprint(self.write(""))

    def test_missing_required_column(self) -> None:
        path = self.write("salon,zona,aa:bb:cc:dd:ee:ff\n301,interior,-50\n")
        with self.assertRaises(FingerprintError):
            load_fingerprint(path)

    def test_no_bssid_columns(self) -> None:
        path = self.write("salon,punto,zona\n301,1,interior\n")
        with self.assertRaises(FingerprintError):
            load_fingerprint(path)

    def test_invalid_point(self) -> None:
        path = self.write("salon,punto,zona,aa:bb:cc:dd:ee:ff\n301,x,interior,-50\n")
        with self.assertRaises(FingerprintError):
            load_fingerprint(path)

    def test_empty_room(self) -> None:
        path = self.write("salon,punto,zona,aa:bb:cc:dd:ee:ff\n,1,interior,-50\n")
        with self.assertRaises(FingerprintError):
            load_fingerprint(path)

    def test_non_finite_rssi(self) -> None:
        path = self.write("salon,punto,zona,aa:bb:cc:dd:ee:ff\n301,1,interior,nan\n")
        with self.assertRaises(FingerprintError):
            load_fingerprint(path)

    def test_no_reference_rows(self) -> None:
        path = self.write("salon,punto,zona,aa:bb:cc:dd:ee:ff\n,,,\n")
        with self.assertRaises(FingerprintError):
            load_fingerprint(path)

    def test_uppercase_bssid_header_is_normalized(self) -> None:
        path = self.write(
            "salon,punto,zona,AA:BB:CC:DD:EE:FF\n301,1,interior,-50\n"
        )
        fingerprint = load_fingerprint(path)
        self.assertEqual(fingerprint.bssids, frozenset({"aa:bb:cc:dd:ee:ff"}))
        self.assertEqual(
            fingerprint.references[0].signals,
            {"aa:bb:cc:dd:ee:ff": -50.0},
        )

    def test_blank_row_is_skipped(self) -> None:
        path = self.write(
            "salon,punto,zona,aa:bb:cc:dd:ee:ff\n"
            "301,1,interior,-50\n"
            ",,,\n"
            "301,2,interior,-60\n"
        )
        fingerprint = load_fingerprint(path)
        self.assertEqual(len(fingerprint.references), 2)


if __name__ == "__main__":
    unittest.main()
