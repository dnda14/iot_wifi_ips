import base64
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambda"))

from ingest.service import IngestService, parse_event
from shared.ips_core import content_hash


def payload(**overrides):
    value = {
        "window_id": "w-device-1-20261129T120000Z-0001",
        "device_id": "device-1",
        "session_id": "session-device-1-1",
        "window_start": "2026-11-29T11:59:45Z",
        "window_end": "2026-11-29T12:00:00Z",
        "model_version": "knn-v1",
        "fingerprint_version": "v1",
        "prediction": {
            "status": "estimated",
            "room": "301",
            "point": 1,
            "zone": "interior",
            "confidence": 0.75,
        },
        "readings_agg": [
            {
                "bssid": "30:b5:c2:ef:3e:f0",
                "rssi_mean": -55.0,
                "rssi_std": 1.5,
                "samples": 3,
            },
            {
                "bssid": "70:0b:01:ef:f6:26",
                "rssi_mean": -62.0,
                "rssi_std": 1.0,
                "samples": 2,
            },
        ],
        "metrics": {
            "raw_bytes": 10,
            "sent_bytes": 100,
            "readings_raw": 5,
            "readings_agg": 2,
        },
    }
    value.update(overrides)
    return value


def event(body, headers=None, **overrides):
    value = {
        "body": json.dumps(body) if not isinstance(body, str) else body,
        "headers": {"authorization": "Bearer secret"} if headers is None else headers,
    }
    value.update(overrides)
    return value


class FakeStore:
    def __init__(self):
        self.items = {}
        self.latest = {}
        self.latest_calls = 0
        self.get_responses = []
        self.create_result = None
        self.latest_error = None

    def get(self, window_id):
        if self.get_responses:
            return self.get_responses.pop(0)
        return self.items.get(window_id)

    def create(self, item, content_hash):
        if self.create_result is not None:
            return self.create_result
        if item["window_id"] in self.items:
            return False
        record = dict(item)
        record.setdefault("content_hash", content_hash)
        self.items[item["window_id"]] = record
        return True

    def update_latest(self, value):
        self.latest_calls += 1
        if self.latest_error is not None:
            raise self.latest_error
        self.latest[value["device_id"]] = dict(value)


class IngestServiceTest(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.clock = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
        self.service = IngestService(
            self.store,
            "secret",
            ttl_seconds=90 * 24 * 60 * 60,
            clock=lambda: self.clock,
        )

    def test_create_returns_201_and_persists_metadata(self):
        body = payload()
        response = self.service.handle(event(body))

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.body["window_id"], body["window_id"])
        self.assertFalse(response.body["duplicate"])
        stored = self.store.items[body["window_id"]]
        self.assertEqual(stored["content_hash"], content_hash(body))
        self.assertEqual(stored["created_at"], "2026-11-29T12:00:00Z")
        self.assertEqual(
            stored["expires_at"],
            int(self.clock.timestamp()) + 90 * 24 * 60 * 60,
        )
        self.assertEqual(self.store.latest["device-1"]["window_id"], body["window_id"])
        self.assertEqual(self.store.latest_calls, 1)

    def test_duplicate_returns_200_without_recreating(self):
        body = payload()
        first = self.service.handle(event(body))
        second = self.service.handle(event(body))

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.body["duplicate"])
        self.assertEqual(len(self.store.items), 1)
        self.assertEqual(self.store.latest_calls, 1)

    def test_conflict_returns_409(self):
        first = payload()
        second = payload(
            window_end="2026-11-29T12:00:15Z",
            prediction={
                "status": "estimated",
                "room": "302",
                "point": 2,
                "zone": "interior",
                "confidence": 0.5,
            },
        )
        self.assertEqual(self.service.handle(event(first)).status_code, 201)
        response = self.service.handle(event(second))

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.body["code"], "conflict")
        self.assertEqual(len(self.store.items), 1)

    def test_race_duplicate_returns_200(self):
        body = payload()
        self.store.get_responses = [
            None,
            {"content_hash": content_hash(body)},
        ]
        self.store.create_result = False
        response = self.service.handle(event(body))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.body["duplicate"])

    def test_race_conflict_returns_409(self):
        body = payload()
        self.store.get_responses = [
            None,
            {"content_hash": content_hash(payload(window_id="other"))},
        ]
        self.store.create_result = False
        response = self.service.handle(event(body))

        self.assertEqual(response.status_code, 409)

    def test_missing_token_returns_401(self):
        response = self.service.handle(event(payload(), headers={}))
        self.assertEqual(response.status_code, 401)

    def test_wrong_token_returns_401(self):
        response = self.service.handle(
            event(payload(), headers={"authorization": "Bearer wrong"})
        )
        self.assertEqual(response.status_code, 401)

    def test_x_api_token_fallback_works(self):
        response = self.service.handle(
            event(payload(), headers={"x-api-token": "secret"})
        )
        self.assertEqual(response.status_code, 201)

    def test_missing_body_returns_400(self):
        response = self.service.handle({"headers": {"authorization": "Bearer secret"}})
        self.assertEqual(response.status_code, 400)

    def test_invalid_json_returns_400(self):
        response = self.service.handle(event("{not-json"))
        self.assertEqual(response.status_code, 400)

    def test_base64_body_is_supported(self):
        body = payload()
        encoded = base64.b64encode(json.dumps(body).encode()).decode()
        response = self.service.handle(
            event(encoded, isBase64Encoded=True)
        )
        self.assertEqual(response.status_code, 201)

    def test_invalid_schema_returns_400(self):
        body = payload()
        del body["window_id"]
        response = self.service.handle(event(body))
        self.assertEqual(response.status_code, 400)

    def test_single_ap_returns_422(self):
        body = payload()
        body["readings_agg"] = body["readings_agg"][:1]
        response = self.service.handle(event(body))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.body["code"], "unprocessable_window")

    def test_unknown_prediction_returns_422(self):
        body = payload()
        body["prediction"] = {
            "status": "unknown",
            "room": None,
            "point": None,
            "zone": None,
            "confidence": None,
        }
        response = self.service.handle(event(body))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.body["code"], "unprocessable_window")

    def test_latest_failure_does_not_fail_ingest(self):
        self.store.latest_error = RuntimeError("boom")
        with self.assertLogs("ingest.service", level="ERROR"):
            response = self.service.handle(event(payload()))
        self.assertEqual(response.status_code, 201)

    def test_parse_event_rejects_non_mapping(self):
        with self.assertRaises(Exception):
            parse_event([])


if __name__ == "__main__":
    unittest.main()
