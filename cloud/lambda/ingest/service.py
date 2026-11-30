"""Pure ingestion service for the cloud windows API."""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import Any, Protocol

from shared.ips_core import (
    ApiResponse,
    ValidationError,
    check_token,
    content_hash,
    idempotency_decision,
    validate_window,
)

LOGGER = logging.getLogger(__name__)
DEFAULT_TTL_SECONDS = 90 * 24 * 60 * 60
MIN_APS = 2


class IngestStore(Protocol):
    """Storage operations required by the ingestion service."""

    def get(self, window_id: str) -> Mapping[str, Any] | None: ...

    def create(self, item: Mapping[str, Any], content_hash: str) -> bool: ...

    def update_latest(self, payload: Mapping[str, Any]) -> None: ...


def _error(status_code: int, code: str, message: str, **extra: Any) -> ApiResponse:
    body: dict[str, Any] = {"error": message, "code": code}
    body.update(extra)
    return ApiResponse(status_code=status_code, body=body)


def _duplicate_response(payload: Mapping[str, Any]) -> ApiResponse:
    return ApiResponse(
        status_code=200,
        body={
            "window_id": payload["window_id"],
            "status": "stored",
            "duplicate": True,
            "fingerprint_version": payload["fingerprint_version"],
        },
    )


def _iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_event(
    event: Mapping[str, Any],
) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    """Extract the JSON payload and headers from an API Gateway event."""
    if not isinstance(event, Mapping):
        raise ValidationError("event must be an object")

    body = event.get("body")
    if body is None:
        raise ValidationError("request body is required")

    if event.get("isBase64Encoded"):
        try:
            body = base64.b64decode(str(body)).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValidationError("request body is not valid base64 UTF-8") from exc

    if isinstance(body, str):
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as exc:
            raise ValidationError("request body must be valid JSON") from exc
    elif isinstance(body, Mapping):
        payload = body
    else:
        raise ValidationError("request body must be a JSON object")

    if not isinstance(payload, Mapping):
        raise ValidationError("request body must be a JSON object")

    headers = event.get("headers") or {}
    if not isinstance(headers, Mapping):
        headers = {}
    return payload, headers


class IngestService:
    """Validate, deduplicate and persist one aggregated window."""

    def __init__(
        self,
        store: IngestStore,
        token: str,
        *,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not isinstance(token, str) or not token:
            raise ValueError("token must be configured")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self._store = store
        self._token = token
        self._ttl_seconds = ttl_seconds
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def handle(self, event: Mapping[str, Any]) -> ApiResponse:
        try:
            payload, headers = parse_event(event)
            check_token(headers, self._token)
            validate_window(payload)
            new_hash = content_hash(payload)
        except ValidationError as exc:
            return _error(exc.status_code, exc.code, exc.message)
        except (TypeError, ValueError):
            return _error(400, "invalid_request", "payload is not JSON-serializable")

        if len(payload["readings_agg"]) < MIN_APS:
            return _error(
                422,
                "unprocessable_window",
                f"at least {MIN_APS} aggregated readings are required",
                window_id=payload["window_id"],
            )
        if payload["prediction"].get("status") != "estimated":
            return _error(
                422,
                "unprocessable_window",
                "only estimated predictions are accepted",
                window_id=payload["window_id"],
            )

        window_id = payload["window_id"]
        existing = self._store.get(window_id)
        existing_hash = existing.get("content_hash") if existing else None
        decision = idempotency_decision(existing_hash, new_hash)

        if decision == "conflict":
            return _error(
                409,
                "conflict",
                "window_id already exists with different content",
                window_id=window_id,
            )
        if decision == "duplicate":
            return _duplicate_response(payload)

        now = self._clock().astimezone(timezone.utc)
        item = dict(payload)
        item["content_hash"] = new_hash
        item["created_at"] = _iso_z(now)
        item["expires_at"] = int(now.timestamp()) + self._ttl_seconds

        created = self._store.create(item, new_hash)
        if not created:
            existing = self._store.get(window_id)
            existing_hash = existing.get("content_hash") if existing else None
            decision = idempotency_decision(existing_hash, new_hash)
            if decision == "duplicate":
                return _duplicate_response(payload)
            return _error(
                409,
                "conflict",
                "window_id already exists with different content",
                window_id=window_id,
            )

        try:
            self._store.update_latest(payload)
        except Exception:
            LOGGER.exception("failed to update latest device for %s", payload["device_id"])

        return ApiResponse(
            status_code=201,
            body={
                "window_id": window_id,
                "status": "stored",
                "duplicate": False,
                "fingerprint_version": payload["fingerprint_version"],
            },
        )
