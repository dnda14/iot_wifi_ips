import copy
import unittest

from shared.ips_core import (
    ValidationError,
    check_token,
    extract_bearer_token,
    validate_window,
)


def valid_payload() -> dict:
    return {
        "window_id": "w-device-001-2026-11-29T15:30:00Z",
        "device_id": "device-001",
        "session_id": "session-001",
        "window_start": "2026-11-29T15:30:00Z",
        "window_end": "2026-11-29T15:30:15Z",
        "model_version": "knn-v1",
        "fingerprint_version": "v1",
        "prediction": {
            "status": "estimated",
            "room": "Lab 3",
            "point": 4,
            "zone": "interior",
            "confidence": 0.72,
        },
        "readings_agg": [
            {
                "bssid": "70:0b:01:ef:f6:26",
                "rssi_mean": -61.5,
                "rssi_std": 2.1,
                "samples": 5,
            },
            {
                "bssid": "70:0b:01:ef:f6:27",
                "rssi_mean": -74.0,
                "rssi_std": 1.4,
                "samples": 4,
            },
        ],
        "metrics": {
            "raw_bytes": 4096,
            "sent_bytes": 640,
            "readings_raw": 18,
            "readings_agg": 2,
        },
    }


class ValidateWindowTests(unittest.TestCase):
    def test_valid_payload_is_returned_unchanged(self) -> None:
        payload = valid_payload()
        self.assertIs(validate_window(payload), payload)

    def test_unknown_prediction_with_nulls_is_valid(self) -> None:
        payload = valid_payload()
        payload["prediction"] = {
            "status": "unknown",
            "room": None,
            "point": None,
            "zone": None,
        }
        validate_window(payload)

    def test_payload_must_be_an_object(self) -> None:
        with self.assertRaises(ValidationError):
            validate_window([])  # type: ignore[arg-type]

    def test_required_top_level_fields(self) -> None:
        for field in (
            "window_id",
            "device_id",
            "session_id",
            "window_start",
            "window_end",
            "model_version",
            "fingerprint_version",
            "prediction",
            "readings_agg",
        ):
            with self.subTest(field=field):
                payload = valid_payload()
                payload.pop(field)
                with self.assertRaises(ValidationError) as context:
                    validate_window(payload)
                self.assertEqual(context.exception.status_code, 400)
                self.assertEqual(context.exception.field, field)

    def test_bad_timestamps(self) -> None:
        cases = [
            ("window_start", "not-a-date"),
            ("window_start", "2026-11-29T15:30:00"),
            ("window_end", "2026-11-29T15:30:00Z"),
            ("window_end", "2026-11-29T15:29:59Z"),
        ]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                payload = valid_payload()
                payload[field] = value
                with self.assertRaises(ValidationError):
                    validate_window(payload)

    def test_prediction_status(self) -> None:
        payload = valid_payload()
        payload["prediction"]["status"] = "maybe"
        with self.assertRaises(ValidationError):
            validate_window(payload)

    def test_estimated_prediction_requires_fields(self) -> None:
        for field in ("room", "point", "zone", "confidence"):
            with self.subTest(field=field):
                payload = valid_payload()
                payload["prediction"].pop(field)
                with self.assertRaises(ValidationError):
                    validate_window(payload)

    def test_estimated_prediction_rejects_null_fields(self) -> None:
        payload = valid_payload()
        payload["prediction"]["room"] = None
        with self.assertRaises(ValidationError):
            validate_window(payload)

    def test_confidence_range(self) -> None:
        for value in (-0.1, 1.1):
            with self.subTest(value=value):
                payload = valid_payload()
                payload["prediction"]["confidence"] = value
                with self.assertRaises(ValidationError):
                    validate_window(payload)

    def test_unknown_prediction_rejects_bad_point(self) -> None:
        payload = valid_payload()
        payload["prediction"] = {
            "status": "unknown",
            "room": None,
            "point": "4",
            "zone": None,
        }
        with self.assertRaises(ValidationError):
            validate_window(payload)

    def test_readings_must_be_non_empty(self) -> None:
        payload = valid_payload()
        payload["readings_agg"] = []
        with self.assertRaises(ValidationError):
            validate_window(payload)

    def test_readings_must_be_a_list(self) -> None:
        payload = valid_payload()
        payload["readings_agg"] = {"bssid": "70:0b:01:ef:f6:26"}
        with self.assertRaises(ValidationError):
            validate_window(payload)

    def test_invalid_bssid(self) -> None:
        payload = valid_payload()
        payload["readings_agg"][0]["bssid"] = "nope"
        with self.assertRaises(ValidationError):
            validate_window(payload)

    def test_duplicate_bssid_is_case_insensitive(self) -> None:
        payload = valid_payload()
        payload["readings_agg"].append(copy.deepcopy(payload["readings_agg"][0]))
        payload["readings_agg"][1]["bssid"] = payload["readings_agg"][0]["bssid"].upper()
        with self.assertRaises(ValidationError):
            validate_window(payload)

    def test_rssi_mean_range(self) -> None:
        for value in (1.0, -121.0, float("nan")):
            with self.subTest(value=value):
                payload = valid_payload()
                payload["readings_agg"][0]["rssi_mean"] = value
                with self.assertRaises(ValidationError):
                    validate_window(payload)

    def test_rssi_std_must_be_non_negative(self) -> None:
        payload = valid_payload()
        payload["readings_agg"][0]["rssi_std"] = -0.1
        with self.assertRaises(ValidationError):
            validate_window(payload)

    def test_samples_must_be_positive_integer(self) -> None:
        for value in (0, -1, 1.5, True):
            with self.subTest(value=value):
                payload = valid_payload()
                payload["readings_agg"][0]["samples"] = value
                with self.assertRaises(ValidationError):
                    validate_window(payload)

    def test_metrics_validation(self) -> None:
        cases = [
            ("raw_bytes", -1),
            ("sent_bytes", 1.5),
            ("readings_raw", True),
        ]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                payload = valid_payload()
                payload["metrics"][key] = value
                with self.assertRaises(ValidationError):
                    validate_window(payload)

        payload = valid_payload()
        payload["metrics"] = "not-an-object"
        with self.assertRaises(ValidationError):
            validate_window(payload)


class TokenTests(unittest.TestCase):
    def test_valid_bearer_token(self) -> None:
        self.assertEqual(
            check_token({"Authorization": "Bearer secret"}, "secret"),
            "secret",
        )

    def test_header_name_is_case_insensitive(self) -> None:
        self.assertEqual(
            check_token({"authorization": "bearer secret"}, "secret"),
            "secret",
        )

    def test_x_api_token_fallback(self) -> None:
        self.assertEqual(check_token({"x-api-token": "secret"}, "secret"), "secret")

    def test_missing_token(self) -> None:
        with self.assertRaises(ValidationError) as context:
            check_token({}, "secret")
        self.assertEqual(context.exception.status_code, 401)
        self.assertEqual(context.exception.code, "unauthorized")

    def test_wrong_token(self) -> None:
        with self.assertRaises(ValidationError) as context:
            check_token({"Authorization": "Bearer nope"}, "secret")
        self.assertEqual(context.exception.status_code, 401)

    def test_malformed_authorization_does_not_fall_back(self) -> None:
        with self.assertRaises(ValidationError):
            check_token(
                {"Authorization": "Basic abc", "x-api-token": "secret"},
                "secret",
            )

    def test_empty_expected_token_is_a_programming_error(self) -> None:
        with self.assertRaises(ValueError):
            check_token({"Authorization": "Bearer secret"}, "")

    def test_extract_bearer_token(self) -> None:
        self.assertEqual(
            extract_bearer_token({"Authorization": "Bearer abc"}),
            "abc",
        )
        self.assertIsNone(extract_bearer_token({"Authorization": "Bearer "}))
        self.assertIsNone(extract_bearer_token({"Authorization": "Basic abc"}))


if __name__ == "__main__":
    unittest.main()
