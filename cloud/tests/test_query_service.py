import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambda"))

from query.service import QueryService


def window(window_id="w-1", device_id="device-1", **overrides):
    value = {
        "window_id": window_id,
        "device_id": device_id,
        "window_start": "2026-11-29T11:59:45Z",
        "window_end": "2026-11-29T12:00:00Z",
        "model_version": "knn-v1",
        "fingerprint_version": "v1",
        "prediction": {
            "status": "estimated",
            "room": "301",
            "point": 1,
            "zone": "interior",
            "confidence": Decimal("0.750"),
        },
        "content_hash": "abc",
        "expires_at": 123,
    }
    value.update(overrides)
    return value


def event(
    path,
    *,
    method="GET",
    headers=None,
    query=None,
    path_params=None,
    route_key=None,
):
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": method}},
        "headers": {"authorization": "Bearer secret"} if headers is None else headers,
        "queryStringParameters": query,
        "pathParameters": path_params,
        "routeKey": route_key or f"{method} {path}",
    }


class FakeStore:
    def __init__(self):
        self.devices = []
        self.latest = {}
        self.history = {}
        self.history_calls = []

    def list_devices(self):
        return self.devices

    def get_latest(self, device_id):
        return self.latest.get(device_id)

    def get_history(self, device_id, limit):
        self.history_calls.append((device_id, limit))
        return self.history.get(device_id, [])[:limit]


class QueryServiceTest(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.service = QueryService(self.store, "secret")

    def test_list_devices_strips_internal_fields(self):
        self.store.devices = [window()]
        response = self.service.handle(event("/api/v1/devices"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.body["count"], 1)
        item = response.body["devices"][0]
        self.assertNotIn("content_hash", item)
        self.assertNotIn("expires_at", item)
        self.assertEqual(item["prediction"]["confidence"], 0.75)

    def test_latest_returns_device(self):
        self.store.latest["device-1"] = window()
        response = self.service.handle(
            event(
                "/api/v1/devices/device-1/latest",
                path_params={"device_id": "device-1"},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.body["device_id"], "device-1")
        self.assertEqual(response.body["latest"]["window_id"], "w-1")

    def test_latest_parses_device_id_from_path(self):
        self.store.latest["device-1"] = window()
        response = self.service.handle(
            event("/api/v1/devices/device-1/latest", path_params={})
        )
        self.assertEqual(response.status_code, 200)

    def test_latest_missing_returns_404(self):
        response = self.service.handle(
            event("/api/v1/devices/missing/latest", path_params={})
        )
        self.assertEqual(response.status_code, 404)

    def test_history_uses_default_limit(self):
        self.store.history["device-1"] = [window()]
        response = self.service.handle(
            event("/api/v1/devices/device-1/history", path_params={})
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.body["count"], 1)
        self.assertEqual(self.store.history_calls[-1], ("device-1", 50))

    def test_history_limit_is_capped(self):
        self.store.history["device-1"] = []
        response = self.service.handle(
            event(
                "/api/v1/devices/device-1/history",
                query={"limit": "999"},
                path_params={},
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.store.history_calls[-1], ("device-1", 200))

    def test_history_invalid_limit_returns_400(self):
        response = self.service.handle(
            event(
                "/api/v1/devices/device-1/history",
                query={"limit": "abc"},
                path_params={},
            )
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.body["code"], "invalid_limit")

    def test_history_non_positive_limit_returns_400(self):
        response = self.service.handle(
            event(
                "/api/v1/devices/device-1/history",
                query={"limit": "0"},
                path_params={},
            )
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_token_returns_401(self):
        response = self.service.handle(
            event("/api/v1/devices", headers={})
        )
        self.assertEqual(response.status_code, 401)

    def test_unknown_route_returns_404(self):
        response = self.service.handle(event("/api/v1/unknown"))
        self.assertEqual(response.status_code, 404)

    def test_route_key_is_supported(self):
        self.store.latest["device-1"] = window()
        response = self.service.handle(
            {
                "headers": {"authorization": "Bearer secret"},
                "routeKey": "GET /api/v1/devices/{device_id}/latest",
                "pathParameters": {"device_id": "device-1"},
                "rawPath": "/api/v1/devices/device-1/latest",
            }
        )
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
