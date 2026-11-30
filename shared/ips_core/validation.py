"""Authentication and schema validation for fog-to-cloud windows."""

from __future__ import annotations

import hmac
import math
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from .fingerprint import BSSID_REGEX


class ValidationError(ValueError):
    """A contract violation that maps directly to an HTTP error response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str = "invalid_request",
        field: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.field = field


def _header_value(headers: Mapping[str, Any] | None, name: str) -> Any:
    if not headers:
        return None
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            return value
    return None


def extract_bearer_token(headers: Mapping[str, Any] | None) -> str | None:
    """Extract a bearer token, falling back to ``x-api-token``."""
    authorization = _header_value(headers, "authorization")
    if authorization is not None:
        parts = str(authorization).strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            token = parts[1].strip()
            if token:
                return token
        return None

    alternate = _header_value(headers, "x-api-token")
    if alternate is not None and str(alternate).strip():
        return str(alternate).strip()
    return None


def check_token(
    headers: Mapping[str, Any] | None,
    expected_token: str,
) -> str:
    """Validate the request token or raise a 401 ``ValidationError``."""
    if not isinstance(expected_token, str) or not expected_token:
        raise ValueError("expected_token must be configured")

    token = extract_bearer_token(headers)
    if token is None or not hmac.compare_digest(token, expected_token):
        raise ValidationError(
            "Invalid or missing token",
            status_code=401,
            code="unauthorized",
        )
    return token


def _require_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(
            f"{field} must be a non-empty string",
            field=field,
        )
    return value


def _require_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field} must be a number", field=field)
    number = float(value)
    if not math.isfinite(number):
        raise ValidationError(f"{field} must be finite", field=field)
    return number


def _require_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer", field=field)
    return value


def _parse_timestamp(value: Any, field: str) -> datetime:
    text = _require_text(value, field).strip()
    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationError(
            f"{field} must be an ISO 8601 timestamp",
            field=field,
        ) from exc
    if parsed.tzinfo is None:
        raise ValidationError(f"{field} must include a timezone", field=field)
    return parsed


def _validate_prediction(prediction: Mapping[str, Any]) -> None:
    status = prediction.get("status")
    if status not in {"estimated", "unknown"}:
        raise ValidationError(
            "prediction.status must be 'estimated' or 'unknown'",
            field="prediction.status",
        )

    confidence = prediction.get("confidence")
    if confidence is not None:
        confidence = _require_number(confidence, "prediction.confidence")
        if not 0.0 <= confidence <= 1.0:
            raise ValidationError(
                "prediction.confidence must be between 0 and 1",
                field="prediction.confidence",
            )

    if status == "estimated":
        _require_text(prediction.get("room"), "prediction.room")
        point = _require_int(prediction.get("point"), "prediction.point")
        if point < 1:
            raise ValidationError(
                "prediction.point must be positive",
                field="prediction.point",
            )
        _require_text(prediction.get("zone"), "prediction.zone")
        if confidence is None:
            raise ValidationError(
                "prediction.confidence is required for estimated predictions",
                field="prediction.confidence",
            )
        return

    room = prediction.get("room")
    if room is not None:
        _require_text(room, "prediction.room")
    point = prediction.get("point")
    if point is not None:
        point = _require_int(point, "prediction.point")
        if point < 1:
            raise ValidationError(
                "prediction.point must be positive",
                field="prediction.point",
            )
    zone = prediction.get("zone")
    if zone is not None:
        _require_text(zone, "prediction.zone")


def _validate_readings(readings: list[Any]) -> None:
    if not readings:
        raise ValidationError(
            "readings_agg must not be empty",
            field="readings_agg",
        )

    seen: set[str] = set()
    for index, item in enumerate(readings):
        prefix = f"readings_agg[{index}]"
        if not isinstance(item, Mapping):
            raise ValidationError(
                f"{prefix} must be an object",
                field=prefix,
            )

        bssid = _require_text(item.get("bssid"), f"{prefix}.bssid").strip().lower()
        if not BSSID_REGEX.fullmatch(bssid):
            raise ValidationError(
                f"{prefix}.bssid is not a valid BSSID",
                field=f"{prefix}.bssid",
            )
        if bssid in seen:
            raise ValidationError(
                f"duplicate BSSID in readings_agg: {bssid}",
                field=f"{prefix}.bssid",
            )
        seen.add(bssid)

        rssi_mean = _require_number(item.get("rssi_mean"), f"{prefix}.rssi_mean")
        if not -120.0 <= rssi_mean <= 0.0:
            raise ValidationError(
                f"{prefix}.rssi_mean must be between -120 and 0",
                field=f"{prefix}.rssi_mean",
            )

        rssi_std = _require_number(item.get("rssi_std"), f"{prefix}.rssi_std")
        if rssi_std < 0.0:
            raise ValidationError(
                f"{prefix}.rssi_std must be non-negative",
                field=f"{prefix}.rssi_std",
            )

        samples = _require_int(item.get("samples"), f"{prefix}.samples")
        if samples < 1:
            raise ValidationError(
                f"{prefix}.samples must be positive",
                field=f"{prefix}.samples",
            )


def _validate_metrics(metrics: Any) -> None:
    if not isinstance(metrics, Mapping):
        raise ValidationError("metrics must be an object", field="metrics")
    for key in ("raw_bytes", "sent_bytes", "readings_raw", "readings_agg"):
        if key not in metrics:
            continue
        value = _require_int(metrics[key], f"metrics.{key}")
        if value < 0:
            raise ValidationError(
                f"metrics.{key} must be non-negative",
                field=f"metrics.{key}",
            )


def validate_window(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    """Validate a fog window payload and return it unchanged."""
    if not isinstance(payload, Mapping):
        raise ValidationError("payload must be a JSON object")

    for field in (
        "window_id",
        "device_id",
        "session_id",
        "model_version",
        "fingerprint_version",
    ):
        _require_text(payload.get(field), field)

    start = _parse_timestamp(payload.get("window_start"), "window_start")
    end = _parse_timestamp(payload.get("window_end"), "window_end")
    if end <= start:
        raise ValidationError(
            "window_end must be after window_start",
            field="window_end",
        )

    prediction = payload.get("prediction")
    if not isinstance(prediction, Mapping):
        raise ValidationError(
            "prediction must be an object",
            field="prediction",
        )
    _validate_prediction(prediction)

    readings = payload.get("readings_agg")
    if not isinstance(readings, list):
        raise ValidationError(
            "readings_agg must be an array",
            field="readings_agg",
        )
    _validate_readings(readings)

    metrics = payload.get("metrics")
    if metrics is not None:
        _validate_metrics(metrics)

    return payload
