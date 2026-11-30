"""Pure query service for the cloud dashboard API."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Protocol

from shared.ips_core import ApiResponse, ValidationError, check_token

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
INTERNAL_FIELDS = {"content_hash", "expires_at"}


class QueryStore(Protocol):
    """Read operations required by the query service."""

    def list_devices(self) -> list[Mapping[str, Any]]: ...

    def get_latest(self, device_id: str) -> Mapping[str, Any] | None: ...

    def get_history(
        self, device_id: str, limit: int
    ) -> list[Mapping[str, Any]]: ...


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _public(item: Mapping[str, Any]) -> Mapping[str, Any]:
    return _jsonable(
        {key: value for key, value in item.items() if key not in INTERNAL_FIELDS}
    )


def _error(status_code: int, code: str, message: str, **extra: Any) -> ApiResponse:
    body: dict[str, Any] = {"error": message, "code": code}
    body.update(extra)
    return ApiResponse(status_code=status_code, body=body)


def _path_parts(event: Mapping[str, Any]) -> tuple[str, str, Mapping[str, Any]]:
    route_key = str(event.get("routeKey") or "")
    path = str(event.get("rawPath") or event.get("path") or "")
    path_parameters = event.get("pathParameters") or {}
    if not isinstance(path_parameters, Mapping):
        path_parameters = {}
    return route_key, path, path_parameters


def _device_id(
    route_key: str,
    path: str,
    path_parameters: Mapping[str, Any],
) -> str | None:
    value = path_parameters.get("device_id") or path_parameters.get("proxy")
    if value:
        return str(value)

    parts = [part for part in path.split("/") if part]
    if (
        len(parts) >= 4
        and parts[0] == "api"
        and parts[1] == "v1"
        and parts[2] == "devices"
    ):
        return parts[3]
    return None


def _limit(event: Mapping[str, Any]) -> int:
    parameters = event.get("queryStringParameters") or {}
    if not isinstance(parameters, Mapping):
        parameters = {}
    raw = parameters.get("limit", DEFAULT_LIMIT)
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "limit must be an integer",
            code="invalid_limit",
            field="limit",
        ) from exc
    if value < 1:
        raise ValidationError(
            "limit must be positive",
            code="invalid_limit",
            field="limit",
        )
    return min(value, MAX_LIMIT)


class QueryService:
    """Handle device, latest and history reads behind the API token."""

    def __init__(self, store: QueryStore, token: str) -> None:
        if not isinstance(token, str) or not token:
            raise ValueError("token must be configured")
        self._store = store
        self._token = token

    def handle(self, event: Mapping[str, Any]) -> ApiResponse:
        if not isinstance(event, Mapping):
            return _error(400, "invalid_request", "event must be an object")

        try:
            check_token(event.get("headers"), self._token)
        except ValidationError as exc:
            return _error(exc.status_code, exc.code, exc.message)

        route_key, path, path_parameters = _path_parts(event)
        normalized_path = path.rstrip("/")
        is_latest = route_key.endswith("/latest") or normalized_path.endswith(
            "/latest"
        )
        is_history = route_key.endswith("/history") or normalized_path.endswith(
            "/history"
        )
        is_list = (
            route_key == "GET /api/v1/devices"
            or normalized_path == "/api/v1/devices"
        )

        if is_list:
            items = [_public(item) for item in self._store.list_devices()]
            return ApiResponse(
                status_code=200,
                body={"devices": items, "count": len(items)},
            )

        if not is_latest and not is_history:
            return _error(404, "not_found", "route not found")

        device_id = _device_id(route_key, path, path_parameters)
        if not device_id:
            return _error(400, "invalid_request", "device_id is required")

        if is_latest:
            item = self._store.get_latest(device_id)
            if item is None:
                return _error(
                    404,
                    "not_found",
                    "device not found",
                    device_id=device_id,
                )
            return ApiResponse(
                status_code=200,
                body={"device_id": device_id, "latest": _public(item)},
            )

        try:
            limit = _limit(event)
        except ValidationError as exc:
            return _error(exc.status_code, exc.code, exc.message)

        items = [
            _public(item)
            for item in self._store.get_history(device_id, limit)
        ]
        return ApiResponse(
            status_code=200,
            body={"device_id": device_id, "count": len(items), "windows": items},
        )
