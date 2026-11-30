import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fog.gateway import FogConfig, FogService
from fog.outbox import Outbox
from shared.ips_core import Fingerprint, FingerprintReference

B1 = "aa:bb:cc:dd:ee:01"
B2 = "aa:bb:cc:dd:ee:02"
B3 = "aa:bb:cc:dd:ee:03"


def make_fingerprint(version: str = "v1") -> Fingerprint:
    return Fingerprint(
        version=version,
        references=(
            FingerprintReference(
                room="R1",
                point=1,
                zone="interior",
                signals={B1: -40.0, B2: -50.0},
            ),
            FingerprintReference(
                room="R1",
                point=2,
                zone="interior",
                signals={B1: -60.0, B2: -70.0},
            ),
        ),
        bssids=frozenset({B1, B2}),
        model="knn-v1",
    )


class FogServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.root = Path(self.tempdir.name)
        self.now = 100.0
        self.wall = datetime(2026, 11, 29, 15, 30, 0, tzinfo=timezone.utc)
        self.config = FogConfig(
            port=18000,
            db_path=self.root / "fog.sqlite3",
            fingerprint_path=self.root / "unused.csv",
            cloud_url="https://cloud.test/api/v1/windows",
            cloud_token="secret",
        )
        self.outbox = Outbox(self.config.db_path)
        self.service = FogService(
            self.config,
            make_fingerprint(),
            self.outbox,
            clock=lambda: self.now,
            wall_clock=lambda: self.wall,
        )

    def advance(self, seconds: float) -> None:
        self.now += seconds
        self.wall += timedelta(seconds=seconds)

    def due_payloads(self) -> list[dict]:
        items = self.outbox.due(now=self.wall.timestamp(), limit=100)
        return [json.loads(item.payload_json) for item in items]

    def test_requires_min_aps(self) -> None:
        result = self.service.process_reading(
            "dev1",
            B1,
            -41.0,
            raw_bytes=100,
        )
        self.assertTrue(result["usado"])
        self.assertEqual(result["aps"], 1)
        self.assertIn("esperando", result)
        self.assertEqual(len(self.outbox), 0)

    def test_prediction_and_window_emission(self) -> None:
        self.service.process_reading("dev1", B1, -41.0, raw_bytes=100)
        self.advance(1)
        result = self.service.process_reading(
            "dev1",
            B2,
            -51.0,
            raw_bytes=100,
        )

        self.assertTrue(result["ventana_enviada"])
        self.assertEqual(result["ubicacion"]["salon"], "R1")
        self.assertEqual(result["ubicacion"]["punto"], 1)

        payloads = self.due_payloads()
        self.assertEqual(len(payloads), 1)
        payload = payloads[0]
        self.assertEqual(payload["device_id"], "dev1")
        self.assertTrue(payload["session_id"].startswith("session-dev1-"))
        self.assertEqual(payload["window_start"], "2026-11-29T15:29:46Z")
        self.assertEqual(payload["window_end"], "2026-11-29T15:30:01Z")
        self.assertEqual(payload["model_version"], "knn-v1")
        self.assertEqual(payload["fingerprint_version"], "v1")
        self.assertEqual(
            payload["prediction"],
            {
                "status": "estimated",
                "room": "R1",
                "point": 1,
                "zone": "interior",
                "confidence": 0.95,
            },
        )
        self.assertEqual(
            [item["bssid"] for item in payload["readings_agg"]],
            [B1, B2],
        )
        self.assertEqual(
            [item["samples"] for item in payload["readings_agg"]],
            [1, 1],
        )
        self.assertEqual(payload["metrics"]["readings_raw"], 2)
        self.assertEqual(payload["metrics"]["readings_agg"], 2)
        self.assertEqual(payload["metrics"]["raw_bytes"], 200)
        self.assertGreater(payload["metrics"]["sent_bytes"], 0)

        history = self.service.history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["dispositivo"], "dev1")
        self.assertEqual(history[0]["salon"], "R1")
        self.assertEqual(history[0]["punto"], 1)
        self.assertEqual(history[0]["confianza"], 0.95)

    def test_window_cadence(self) -> None:
        self.service.process_reading("dev1", B1, -41.0, raw_bytes=100)
        self.advance(1)
        self.service.process_reading("dev1", B2, -51.0, raw_bytes=100)
        self.assertEqual(len(self.outbox), 1)

        self.advance(5)
        result = self.service.process_reading(
            "dev1",
            B1,
            -42.0,
            raw_bytes=100,
        )
        self.assertFalse(result["ventana_enviada"])
        self.assertEqual(len(self.outbox), 1)

        self.advance(11)
        result = self.service.process_reading(
            "dev1",
            B2,
            -52.0,
            raw_bytes=100,
        )
        self.assertTrue(result["ventana_enviada"])
        self.assertEqual(len(self.outbox), 2)

        payloads = self.due_payloads()
        self.assertTrue(payloads[-1]["window_id"].endswith("-0002"))
        second = payloads[-1]["readings_agg"]
        self.assertEqual(
            [(item["bssid"], item["samples"]) for item in second],
            [(B1, 1), (B2, 1)],
        )

    def test_unknown_bssid(self) -> None:
        result = self.service.process_reading("dev1", B3, -50.0)
        self.assertFalse(result["usado"])
        self.assertEqual(result["motivo"], "BSSID fuera del fingerprint")
        self.assertEqual(len(self.outbox), 0)

        diagnostics = self.service.snapshot()["diagnostico"]
        self.assertEqual(diagnostics["dev1"]["desconocidas"], 1)
        self.assertEqual(diagnostics["dev1"]["conocidas"], 0)

    def test_snapshot_and_status(self) -> None:
        self.service.process_reading("dev1", B1, -41.0, raw_bytes=100)
        self.advance(1)
        self.service.process_reading("dev1", B2, -51.0, raw_bytes=100)

        snapshot = self.service.snapshot()
        self.assertEqual(snapshot["dispositivos"], ["dev1"])
        self.assertEqual(snapshot["lecturas"], 2)
        self.assertEqual(snapshot["ubicaciones"]["dev1"]["salon"], "R1")
        self.assertEqual(snapshot["diagnostico"]["dev1"]["aps_ventana"], 2)
        self.assertEqual(snapshot["ultima"]["dispositivo"], "dev1")

        status = self.service.status()
        self.assertEqual(status["referencias"], 2)
        self.assertEqual(status["bssids"], 2)
        self.assertEqual(
            status["plano"],
            {"R1": {"interior": [1, 2], "pasillo": []}},
        )
        self.assertEqual(status["outbox_pendientes"], 1)
        self.assertTrue(status["cloud_habilitado"])
        self.assertEqual(status["fingerprint_version"], "v1")

    def test_cloud_disabled_does_not_enqueue(self) -> None:
        config = FogConfig(
            port=18001,
            db_path=self.root / "local.sqlite3",
            fingerprint_path=self.root / "unused.csv",
            cloud_url=None,
        )
        outbox = Outbox(config.db_path)
        service = FogService(
            config,
            make_fingerprint(),
            outbox,
            clock=lambda: self.now,
            wall_clock=lambda: self.wall,
        )
        service.process_reading("dev1", B1, -41.0, raw_bytes=100)
        self.advance(1)
        result = service.process_reading("dev1", B2, -51.0, raw_bytes=100)
        self.assertTrue(result["ventana_enviada"])
        self.assertEqual(len(outbox), 0)
        self.assertEqual(len(service.history()), 1)
        self.assertFalse(service.status()["cloud_habilitado"])

    def test_apply_fingerprint_changes_version(self) -> None:
        self.service.process_reading("dev1", B1, -41.0, raw_bytes=100)
        self.advance(1)
        self.service.process_reading("dev1", B2, -51.0, raw_bytes=100)

        self.service.apply_fingerprint(make_fingerprint("v2"))
        self.assertEqual(
            self.service.status()["fingerprint_version"],
            "v2",
        )

        self.advance(16)
        self.service.process_reading("dev1", B1, -41.0, raw_bytes=100)
        self.service.process_reading("dev1", B2, -51.0, raw_bytes=100)
        payloads = self.due_payloads()
        self.assertEqual(payloads[-1]["fingerprint_version"], "v2")

    def test_invalid_inputs(self) -> None:
        cases = [
            ("", B1, -50.0, 0),
            ("dev1", "nope", -50.0, 0),
            ("dev1", B1, 1.0, 0),
            ("dev1", B1, float("nan"), 0),
            ("dev1", B1, -50.0, -1),
        ]
        for device, bssid, rssi, raw_bytes in cases:
            with self.subTest(device=device, bssid=bssid, rssi=rssi):
                with self.assertRaises(ValueError):
                    self.service.process_reading(
                        device,
                        bssid,
                        rssi,
                        raw_bytes=raw_bytes,
                    )


if __name__ == "__main__":
    unittest.main()
