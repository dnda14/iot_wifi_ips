"""Pure request handling for the cloud ingestion Lambda."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from .idempotency import content_hash, idempotency_decision
from .validation import ValidationError, check_token, validate_window


@dataclass(frozen=True, slots=True)
class ApiResponse:
    """An HTTP response independent of any web framework."""

    status_code: int
    body: Mapping[str, Any]

    def as_lambda_response(self) -> dict[str, Any]:
        return {
            "statusCode": self.status_code,
            "headers": {"content-type": "application/json"},
            "body": json.dumps(self.body, ensure_ascii=False),
        }


class WindowStore(Protocol):
    """Storage contract required by ``handle_window``."""

    def get(self, window_id: str) -> Mapping[str, Any] | None: ...

    def put(self, payload: Mapping[str, Any], content_hash: str) -> None: ...


class InMemoryWindowStore:
    """Small store used by tests and local contract checks."""

    def __init__(self) -> None:
        self._records: dict[str, dict[str, Any]] = {}

    def get(self, window_id: str) -> Mapping[str, Any] | None:
        return self._records.get(window_id)

    def put(self, payload: Mapping[str, Any], content_hash: str) -> None:
        self._records[payload["window_id"]] = {
            "payload": payload,
            "content_hash": content_hash,
        }

    def __len__(self) -> int:
        return len(self._records)


def _error(status_code: int, code: str, message: str, **extra: Any) -> ApiResponse:
    body: dict[str, Any] = {"error": message, "code": code}
    body.update(extra)
    return ApiResponse(status_code=status_code, body=body)


def handle_window(
    payload: Mapping[str, Any],
    headers: Mapping[str, Any] | None,
    expected_token: str,
    store: WindowStore,
) -> ApiResponse:
    """Validate, deduplicate and store one aggregated window."""
    try:
        check_token(headers, expected_token)
    except ValidationError as exc:
        return _error(exc.status_code, exc.code, exc.message)

    try:
        validate_window(payload)
    except ValidationError as exc:
        return _error(exc.status_code, exc.code, exc.message)

    try:
        new_hash = content_hash(payload)
    except (TypeError, ValueError):
        return _error(400, "invalid_request", "payload is not JSON-serializable")

    window_id = payload["window_id"]
    existing = store.get(window_id)
    existing_hash = existing.get("content_hash") if existing else None
    decision = idempotency_decision(existing_hash, new_hash)

    if decision == "conflict":
        return _error(
            409,
            "conflict",
            "window_id already exists with different content",
            window_id=window_id,
        )

    body = {
        "window_id": window_id,
        "status": "stored",
        "duplicate": decision == "duplicate",
        "fingerprint_version": payload["fingerprint_version"],
    }
    if decision == "duplicate":
        return ApiResponse(status_code=200, body=body)

    store.put(payload, new_hash)
    return ApiResponse(status_code=201, body=body)
