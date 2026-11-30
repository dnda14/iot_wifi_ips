import csv
import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

from shared.ips_core import BSSID_REGEX, KnnModel, load_fingerprint

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "procesamiento" / "datos_entrada"
FINGERPRINT = DATA / "fingerprint.csv"
ESCANEOS = DATA / "escaneos.csv"
LEGACY_SERVER = DATA / "servidor_ips.py"


class LegacyParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tempdir = tempfile.TemporaryDirectory()
        temp_path = Path(cls.tempdir.name)
        shutil.copy(LEGACY_SERVER, temp_path / "servidor_ips.py")
        shutil.copy(FINGERPRINT, temp_path / "fingerprint.csv")

        spec = importlib.util.spec_from_file_location(
            "legacy_servidor_ips",
            temp_path / "servidor_ips.py",
        )
        assert spec is not None and spec.loader is not None
        cls.legacy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.legacy)

        cls.fingerprint = load_fingerprint(FINGERPRINT)
        cls.model = KnnModel(cls.fingerprint)

        with ESCANEOS.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            cls.fieldnames = reader.fieldnames or []
            cls.rows = list(reader)

        cls.bssid_columns = [
            name
            for name in cls.fieldnames
            if BSSID_REGEX.fullmatch(name.strip().lower())
        ]

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls.tempdir.cleanup()
        except OSError:
            pass

    @staticmethod
    def signals_for(row: dict) -> dict[str, float]:
        return {
            name.strip().lower(): float(row[name])
            for name in LegacyParityTests.bssid_columns
            if (row[name] or "").strip()
        }

    def test_references_match_legacy(self) -> None:
        self.assertEqual(len(self.legacy.REFERENCES), len(self.fingerprint.references))
        for legacy_ref, reference in zip(
            self.legacy.REFERENCES,
            self.fingerprint.references,
        ):
            self.assertEqual(legacy_ref["salon"], reference.room)
            self.assertEqual(legacy_ref["punto"], reference.point)
            self.assertEqual(legacy_ref["zona"], reference.zone)
            self.assertEqual(legacy_ref["signals"], dict(reference.signals))

    def test_bssids_match_legacy(self) -> None:
        self.assertEqual(set(self.legacy.BSSIDS), set(self.fingerprint.bssids))

    def test_every_scan_matches_legacy(self) -> None:
        predicted = 0
        unknown = 0
        for index, row in enumerate(self.rows):
            signals = self.signals_for(row)
            legacy = self.legacy.predict(signals)
            shared = self.model.predict(signals)

            if legacy is None:
                self.assertIsNone(shared, index)
                unknown += 1
                continue

            self.assertIsNotNone(shared, index)
            assert shared is not None
            self.assertEqual(
                (shared.room, shared.point, shared.zone),
                (legacy["salon"], legacy["punto"], legacy["zona"]),
                index,
            )
            self.assertEqual(shared.confidence, legacy["confianza"], index)
            self.assertEqual(shared.aps, legacy["aps"], index)
            self.assertEqual(shared.neighbors, legacy["vecinos"], index)
            predicted += 1

        self.assertEqual(predicted + unknown, len(self.rows))
        self.assertEqual(unknown, 0)
        self.assertGreater(predicted, 0)

    def test_first_scan_is_frozen(self) -> None:
        prediction = self.model.predict(self.signals_for(self.rows[0]))
        self.assertIsNotNone(prediction)
        assert prediction is not None
        self.assertEqual(
            (prediction.room, prediction.point, prediction.zone),
            ("301", 2, "interior"),
        )
        self.assertEqual(prediction.confidence, 0.346)
        self.assertEqual(prediction.aps, 7)
        self.assertEqual(prediction.neighbors, 3)


if __name__ == "__main__":
    unittest.main()
