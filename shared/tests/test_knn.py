import unittest

from shared.ips_core import (
    Fingerprint,
    FingerprintReference,
    KnnConfig,
    KnnModel,
    Prediction,
)

B1 = "aa:bb:cc:dd:ee:01"
B2 = "aa:bb:cc:dd:ee:02"
B3 = "aa:bb:cc:dd:ee:03"


def reference(room: str, point: int, b1: float, b2: float) -> FingerprintReference:
    return FingerprintReference(
        room=room,
        point=point,
        zone="interior",
        signals={B1: b1, B2: b2},
    )


def fingerprint(*references: FingerprintReference) -> Fingerprint:
    return Fingerprint(
        version="test",
        references=references,
        bssids=frozenset({B1, B2, B3}),
    )


class KnnPredictTests(unittest.TestCase):
    def setUp(self) -> None:
        self.model = KnnModel(
            fingerprint(
                reference("R1", 1, -40.0, -50.0),
                reference("R1", 2, -60.0, -70.0),
                reference("R2", 1, -80.0, -90.0),
            )
        )

    def test_nearest_reference_wins(self) -> None:
        prediction = self.model.predict({B1: -41.0, B2: -51.0})
        self.assertIsNotNone(prediction)
        assert prediction is not None
        self.assertEqual(prediction.status, "estimated")
        self.assertEqual(prediction.room, "R1")
        self.assertEqual(prediction.point, 1)
        self.assertEqual(prediction.zone, "interior")
        self.assertEqual(prediction.confidence, 0.927)
        self.assertEqual(prediction.aps, 2)
        self.assertEqual(prediction.neighbors, 3)

    def test_unknown_aps_are_counted(self) -> None:
        prediction = self.model.predict({B1: -41.0, B2: -51.0, B3: -70.0})
        self.assertIsNotNone(prediction)
        assert prediction is not None
        self.assertEqual(prediction.aps, 3)

    def test_min_aps_rejects_single_ap(self) -> None:
        self.assertIsNone(self.model.predict({B1: -41.0}))

    def test_empty_signals(self) -> None:
        self.assertIsNone(self.model.predict({}))

    def test_k1_uses_only_nearest(self) -> None:
        model = KnnModel(
            fingerprint(
                reference("R1", 1, -40.0, -50.0),
                reference("R1", 2, -60.0, -70.0),
            ),
            KnnConfig(k=1),
        )
        prediction = model.predict({B1: -41.0, B2: -51.0})
        self.assertIsNotNone(prediction)
        assert prediction is not None
        self.assertEqual(prediction.confidence, 1.0)
        self.assertEqual(prediction.neighbors, 1)

    def test_invalid_bssid_key(self) -> None:
        with self.assertRaises(ValueError):
            self.model.predict({"not-a-bssid": -50.0})

    def test_non_finite_rssi(self) -> None:
        with self.assertRaises(ValueError):
            self.model.predict({B1: float("nan")})

    def test_deterministic(self) -> None:
        signals = {B1: -41.0, B2: -51.0}
        self.assertEqual(self.model.predict(signals), self.model.predict(signals))


class KnnAbsentValueTests(unittest.TestCase):
    def test_signal_at_absent_value_still_participates(self) -> None:
        model = KnnModel(
            fingerprint(reference("R1", 1, -50.0, -60.0)),
        )
        prediction = model.predict({B1: -100.0, B2: -60.0})
        self.assertIsNotNone(prediction)
        assert prediction is not None
        self.assertEqual(prediction.room, "R1")
        self.assertEqual(prediction.aps, 2)

    def test_reference_at_absent_value_is_ignored(self) -> None:
        model = KnnModel(
            fingerprint(
                FingerprintReference(
                    room="R1",
                    point=1,
                    zone="interior",
                    signals={B1: -100.0, B2: -60.0},
                )
            ),
        )
        self.assertIsNone(model.predict({B1: -50.0, B2: -60.0}))


class KnnConfigTests(unittest.TestCase):
    def test_defaults(self) -> None:
        config = KnnConfig()
        self.assertEqual((config.k, config.min_aps, config.absent), (3, 2, -100.0))

    def test_rejects_invalid_values(self) -> None:
        for kwargs in ({"k": 0}, {"k": True}, {"min_aps": 0}, {"min_aps": -1}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    KnnConfig(**kwargs)  # type: ignore[arg-type]


class PredictionTests(unittest.TestCase):
    def test_unknown_factory(self) -> None:
        prediction = Prediction.unknown(aps=3)
        self.assertEqual(prediction.status, "unknown")
        self.assertIsNone(prediction.room)
        self.assertEqual(prediction.confidence, 0.0)
        self.assertEqual(prediction.aps, 3)
        self.assertEqual(
            prediction.to_dict(),
            {
                "status": "unknown",
                "room": None,
                "point": None,
                "zone": None,
                "confidence": 0.0,
                "aps": 3,
                "neighbors": 0,
            },
        )


if __name__ == "__main__":
    unittest.main()
