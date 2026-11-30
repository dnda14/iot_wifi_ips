import copy
import json
import unittest

from shared.ips_core import (
    InMemoryWindowStore,
    content_hash,
    handle_window,
)

TOKEN = "secret"
HEADERS = {"Authorization": "Bearer secret"}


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
            }
        ],
    }


class HandleWindowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = InMemoryWindowStore()

    def test_first_insert_returns_201(self) -> None:
        payload = valid_payload()
        response = handle_window(payload, HEADERS, TOKEN, self.store)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.body,
            {
                "window_id": payload["window_id"],
                "status": "stored",
                "duplicate": False,
                "fingerprint_version": "v1",
            },
        )
        self.assertEqual(len(self.store), 1)

    def test_retry_returns_200_duplicate(self) -> None:
        payload = valid_payload()
        first = handle_window(payload, HEADERS, TOKEN, self.store)
        second = handle_window(payload, HEADERS, TOKEN, self.store)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.body["duplicate"])
        self.assertEqual(len(self.store), 1)

    def test_same_id_with_different_content_is_409(self) -> None:
        original = valid_payload()
        handle_window(original, HEADERS, TOKEN, self.store)

        changed = copy.deepcopy(original)
        changed["readings_agg"][0]["rssi_mean"] = -60.0
        response = handle_window(changed, HEADERS, TOKEN, self.store)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.body["code"], "conflict")
        self.assertEqual(response.body["window_id"], original["window_id"])
        self.assertEqual(len(self.store), 1)
        record = self.store.get(original["window_id"])
        assert record is not None
        self.assertEqual(record["content_hash"], content_hash(original))
        self.assertEqual(record["payload"], original)

    def test_missing_token_is_401(self) -> None:
        response = handle_window(valid_payload(), {}, TOKEN, self.store)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(len(self.store), 0)

    def test_wrong_token_is_401(self) -> None:
        response = handle_window(
            valid_payload(),
            {"Authorization": "Bearer nope"},
            TOKEN,
            self.store,
        )
        self.assertEqual(response.status_code, 401)

    def test_invalid_payload_is_400(self) -> None:
        payload = valid_payload()
        payload.pop("window_id")
        response = handle_window(payload, HEADERS, TOKEN, self.store)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.body["code"], "invalid_request")
        self.assertEqual(len(self.store), 0)

    def test_token_is_checked_before_payload(self) -> None:
        payload = valid_payload()
        payload.pop("window_id")
        response = handle_window(payload, {}, TOKEN, self.store)
        self.assertEqual(response.status_code, 401)

    def test_different_window_ids_create_two_records(self) -> None:
        first = valid_payload()
        second = valid_payload()
        second["window_id"] = "w-device-001-2026-11-29T15:31:00Z"
        self.assertEqual(
            handle_window(first, HEADERS, TOKEN, self.store).status_code,
            201,
        )
        self.assertEqual(
            handle_window(second, HEADERS, TOKEN, self.store).status_code,
            201,
        )
        self.assertEqual(len(self.store), 2)

    def test_lambda_response_shape(self) -> None:
        response = handle_window(valid_payload(), HEADERS, TOKEN, self.store)
        lambda_response = response.as_lambda_response()
        self.assertEqual(lambda_response["statusCode"], 201)
        self.assertEqual(
            lambda_response["headers"],
            {"content-type": "application/json"},
        )
        self.assertEqual(
            json.loads(lambda_response["body"]),
            dict(response.body),
        )


if __name__ == "__main__":
    unittest.main()
