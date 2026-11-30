import unittest

from shared.ips_core import (
    AggregatedReading,
    aggregate_readings,
    normalize_bssid,
    signals_from_aggregated,
    signals_from_raw,
)

B1 = "aa:bb:cc:dd:ee:01"
B2 = "aa:bb:cc:dd:ee:02"


class NormalizeBssidTests(unittest.TestCase):
    def test_lowercases_and_strips(self) -> None:
        self.assertEqual(normalize_bssid("  AA:BB:CC:DD:EE:01 "), B1)

    def test_rejects_invalid(self) -> None:
        for value in ("", "not-a-bssid", "aa:bb:cc:dd:ee", 123):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_bssid(value)  # type: ignore[arg-type]


class AggregateReadingsTests(unittest.TestCase):
    def test_computes_mean_std_and_samples(self) -> None:
        result = aggregate_readings(
            [(B1, -60.0), (B1, -62.0), (B2, -70.0)]
        )
        self.assertEqual([item.bssid for item in result], [B1, B2])

        first, second = result
        self.assertEqual(first.rssi_mean, -61.0)
        self.assertEqual(first.rssi_std, 1.0)
        self.assertEqual(first.samples, 2)
        self.assertEqual(second.rssi_mean, -70.0)
        self.assertEqual(second.rssi_std, 0.0)
        self.assertEqual(second.samples, 1)

    def test_accepts_mappings(self) -> None:
        result = aggregate_readings(
            [
                {"bssid": B1, "rssi": -60},
                {"router_bssid": B2, "rssi": -70},
            ]
        )
        self.assertEqual([item.bssid for item in result], [B1, B2])

    def test_empty_input(self) -> None:
        self.assertEqual(aggregate_readings([]), [])

    def test_rejects_out_of_range_rssi(self) -> None:
        for value in (1.0, -121.0, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    aggregate_readings([(B1, value)])

    def test_rejects_invalid_bssid(self) -> None:
        with self.assertRaises(ValueError):
            aggregate_readings([("nope", -60.0)])

    def test_rejects_malformed_item(self) -> None:
        for item in ("not-a-reading", (B1, -60.0, "extra")):
            with self.subTest(item=item):
                with self.assertRaises(ValueError):
                    aggregate_readings([item])


class SignalsTests(unittest.TestCase):
    def test_signals_from_raw(self) -> None:
        signals = signals_from_raw([(B1, -60.0), (B1, -62.0), (B2, -70.0)])
        self.assertEqual(signals, {B1: -61.0, B2: -70.0})

    def test_signals_from_aggregated(self) -> None:
        signals = signals_from_aggregated(
            [
                AggregatedReading(B1, -61.0, 1.0, 2),
                {"bssid": B2, "rssi_mean": -70.0, "rssi_std": 0.0, "samples": 1},
            ]
        )
        self.assertEqual(signals, {B1: -61.0, B2: -70.0})

    def test_signals_from_aggregated_rejects_duplicates(self) -> None:
        with self.assertRaises(ValueError):
            signals_from_aggregated(
                [
                    AggregatedReading(B1, -61.0, 1.0, 2),
                    AggregatedReading(B1.upper(), -62.0, 1.0, 2),
                ]
            )


class AggregatedReadingTests(unittest.TestCase):
    def test_to_dict(self) -> None:
        reading = AggregatedReading(B1.upper(), -61.0, 1.5, 3)
        self.assertEqual(
            reading.to_dict(),
            {
                "bssid": B1,
                "rssi_mean": -61.0,
                "rssi_std": 1.5,
                "samples": 3,
            },
        )

    def test_rejects_invalid_values(self) -> None:
        cases = [
            dict(bssid=B1, rssi_mean=-61.0, rssi_std=1.0, samples=0),
            dict(bssid=B1, rssi_mean=-61.0, rssi_std=-1.0, samples=1),
            dict(bssid=B1, rssi_mean=float("nan"), rssi_std=1.0, samples=1),
            dict(bssid=B1, rssi_mean=1.0, rssi_std=1.0, samples=1),
            dict(bssid=B1, rssi_mean=-61.0, rssi_std=1.0, samples=True),
        ]
        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    AggregatedReading(**case)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
