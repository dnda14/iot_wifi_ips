"""Pure alert evaluation and dispatch for cloud windows."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol

LOGGER = logging.getLogger(__name__)

DEVICE_CONNECTED = "device_connected"
ZONE_ENTERED = "zone_entered"
LOW_CONFIDENCE = "low_confidence"
UNAUTHORIZED_ZONE = "unauthorized_zone"
OFFLINE = "offline"


@dataclass(frozen=True, slots=True)
class AlertConfig:
    """Thresholds and cooldown applied to every alert rule."""

    confidence_threshold: float = 0.5
    allowed_zones: frozenset[str] = frozenset({"interior"})
    cooldown_seconds: int = 300
    offline_threshold_seconds: int = 600
    notify_on_connect: bool = False
    notify_on_zone_entered: bool = False
    notify_on_low_confidence: bool = True
    notify_on_unauthorized_zone: bool = True
    monitored_zones: frozenset[str] | None = None

    def __post_init__(self) -> None:
        if isinstance(self.confidence_threshold, bool):
            raise ValueError("confidence_threshold must be a number")
        threshold = float(self.confidence_threshold)
        if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
            raise ValueError("confidence_threshold must be between 0 and 1")
        object.__setattr__(self, "confidence_threshold", threshold)

        zones = self.allowed_zones
        if isinstance(zones, str):
            zones = [zones]
        normalized = frozenset(
            str(zone).strip().lower()
            for zone in zones
            if str(zone).strip()
        )
        object.__setattr__(self, "allowed_zones", normalized)

        if self.monitored_zones is not None:
            m_zones = self.monitored_zones
            if isinstance(m_zones, str):
                m_zones = [m_zones]
            normalized_m = frozenset(
                str(z).strip().lower() for z in m_zones if str(z).strip()
            )
            object.__setattr__(self, "monitored_zones", normalized_m)

        for name in ("cooldown_seconds", "offline_threshold_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool):
                raise ValueError(f"{name} must be a positive integer")
            try:
                seconds = int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{name} must be a positive integer") from exc
            if seconds < 1:
                raise ValueError(f"{name} must be a positive integer")
            object.__setattr__(self, name, seconds)


@dataclass(frozen=True, slots=True)
class Alert:
    """One deduplicated alert ready to be published."""

    rule: str
    device_id: str
    window_id: str
    room: str | None
    point: int | None
    zone: str | None
    confidence: float
    detected_at: str
    message: str

    @property
    def key(self) -> str:
        if self.rule == ZONE_ENTERED and self.zone:
            normalized_zone = self.zone.strip().lower()
            return f"{self.device_id}#{self.rule}#{normalized_zone}"
        return f"{self.device_id}#{self.rule}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "device_id": self.device_id,
            "window_id": self.window_id,
            "room": self.room,
            "point": self.point,
            "zone": self.zone,
            "confidence": self.confidence,
            "detected_at": self.detected_at,
            "message": self.message,
        }


class AlertStore(Protocol):
    """Storage operations required by the alert service."""

    def claim(self, key: str, now: datetime, ttl_seconds: int) -> bool: ...

    def release(self, key: str) -> None: ...

    def scan_devices(self) -> list[Mapping[str, Any]]: ...


class Notifier(Protocol):
    """Delivery adapter for alerts."""

    def publish(self, alert: Alert) -> None: ...


@dataclass(frozen=True, slots=True)
class StreamResult:
    processed: int = 0
    published: int = 0
    skipped: int = 0
    failures: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class OfflineResult:
    scanned: int = 0
    published: int = 0
    skipped: int = 0
    errors: tuple[str, ...] = ()


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _as_float(value: Any, default: float | None = None) -> float | None:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return number


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or not number.is_integer():
        return None
    return int(number)


def _parse_timestamp(value: Any) -> datetime | None:
    text = _text(value)
    if text is None:
        return None
    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _utc_now(clock: Callable[[], datetime]) -> datetime:
    value = clock()
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def evaluate_window(
    window: Mapping[str, Any],
    config: AlertConfig | None = None,
) -> list[Alert]:
    """Return all alerts triggered by one aggregated window."""
    settings = config or AlertConfig()
    if not isinstance(window, Mapping):
        return []

    prediction = window.get("prediction")
    if not isinstance(prediction, Mapping):
        return []
    if prediction.get("status") != "estimated":
        return []

    device_id = _text(window.get("device_id"))
    window_id = _text(window.get("window_id"))
    if device_id is None or window_id is None:
        return []

    room = _text(prediction.get("room"))
    point = _as_int(prediction.get("point"))
    zone = _text(prediction.get("zone"))
    confidence = _as_float(prediction.get("confidence"), 0.0)
    if confidence is None:
        confidence = 0.0
    detected_at = _text(window.get("window_end")) or _iso_z(
        datetime.now(timezone.utc)
    )

    alerts: list[Alert] = []
    zone_key = (zone or "").strip().lower()

    if settings.notify_on_connect:
        alerts.append(
            Alert(
                rule=DEVICE_CONNECTED,
                device_id=device_id,
                window_id=window_id,
                room=room,
                point=point,
                zone=zone,
                confidence=confidence,
                detected_at=detected_at,
                message=(
                    f"Dispositivo conectado: '{device_id}' activo en "
                    f"sala {room or 'desconocida'} punto {point if point is not None else '?'} "
                    f"(zona '{zone or 'desconocida'}', confianza {confidence:.2f})."
                ),
            )
        )

    if settings.notify_on_zone_entered and zone_key:
        if settings.monitored_zones is None or zone_key in settings.monitored_zones:
            alerts.append(
                Alert(
                    rule=ZONE_ENTERED,
                    device_id=device_id,
                    window_id=window_id,
                    room=room,
                    point=point,
                    zone=zone,
                    confidence=confidence,
                    detected_at=detected_at,
                    message=(
                        f"Dispositivo '{device_id}' ingresó a la zona '{zone}' "
                        f"(sala {room or '?'}, punto {point if point is not None else '?'}, "
                        f"confianza {confidence:.2f})."
                    ),
                )
            )

    if settings.notify_on_low_confidence and confidence < settings.confidence_threshold:
        alerts.append(
            Alert(
                rule=LOW_CONFIDENCE,
                device_id=device_id,
                window_id=window_id,
                room=room,
                point=point,
                zone=zone,
                confidence=confidence,
                detected_at=detected_at,
                message=(
                    f"Confianza baja ({confidence:.2f}) para "
                    f"{room or 'sala desconocida'} "
                    f"punto {point if point is not None else '?'}."
                ),
            )
        )

    if settings.notify_on_unauthorized_zone and zone_key not in settings.allowed_zones:
        alerts.append(
            Alert(
                rule=UNAUTHORIZED_ZONE,
                device_id=device_id,
                window_id=window_id,
                room=room,
                point=point,
                zone=zone,
                confidence=confidence,
                detected_at=detected_at,
                message=(
                    f"Zona no autorizada: {zone or 'desconocida'} "
                    f"(sala {room or '?'}, "
                    f"punto {point if point is not None else '?'})."
                ),
            )
        )

    return alerts


class AlertService:
    """Evaluate stream records and offline devices, then publish alerts."""

    def __init__(
        self,
        store: AlertStore,
        notifier: Notifier,
        config: AlertConfig | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._notifier = notifier
        self._config = config or AlertConfig()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def handle_stream(
        self,
        event: Mapping[str, Any],
        *,
        deserialize: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
    ) -> StreamResult:
        if not isinstance(event, Mapping):
            return StreamResult(errors=("event must be an object",))
        records = event.get("Records")
        if not isinstance(records, list):
            return StreamResult(errors=("Records must be an array",))

        now = _utc_now(self._clock)
        processed = 0
        published = 0
        skipped = 0
        failures: list[str] = []
        errors: list[str] = []

        for record in records:
            if not isinstance(record, Mapping):
                skipped += 1
                continue
            processed += 1

            event_name = str(record.get("eventName") or "").upper()
            if event_name not in {"INSERT", "MODIFY"}:
                skipped += 1
                continue

            dynamodb = record.get("dynamodb")
            if not isinstance(dynamodb, Mapping):
                skipped += 1
                continue
            raw_image = dynamodb.get("NewImage")
            if not isinstance(raw_image, Mapping):
                skipped += 1
                continue

            try:
                window = (
                    deserialize(raw_image)
                    if deserialize is not None
                    else raw_image
                )
                if not isinstance(window, Mapping):
                    raise ValueError("NewImage must deserialize to an object")
            except Exception as exc:
                errors.append(f"record decode failed: {exc}")
                skipped += 1
                continue

            record_failed = False
            for alert in evaluate_window(window, self._config):
                try:
                    if self._dispatch(alert, now):
                        published += 1
                    else:
                        skipped += 1
                except Exception as exc:
                    errors.append(f"{alert.key}: {exc}")
                    record_failed = True
                    break

            if record_failed:
                record_id = _record_id(record)
                if record_id is not None:
                    failures.append(record_id)

        return StreamResult(
            processed=processed,
            published=published,
            skipped=skipped,
            failures=tuple(failures),
            errors=tuple(errors),
        )

    def handle_offline(
        self,
        devices: Iterable[Mapping[str, Any]],
    ) -> OfflineResult:
        now = _utc_now(self._clock)
        scanned = 0
        published = 0
        skipped = 0
        errors: list[str] = []

        for item in devices:
            scanned += 1
            if not isinstance(item, Mapping):
                skipped += 1
                continue

            device_id = _text(item.get("device_id"))
            updated = _parse_timestamp(item.get("updated_at"))
            if device_id is None or updated is None:
                skipped += 1
                continue

            age = (now - updated).total_seconds()
            if age < self._config.offline_threshold_seconds:
                skipped += 1
                continue

            prediction = item.get("prediction")
            if not isinstance(prediction, Mapping):
                prediction = {}
            room = _text(prediction.get("room"))
            point = _as_int(prediction.get("point"))
            zone = _text(prediction.get("zone"))
            confidence = _as_float(prediction.get("confidence"), 0.0)
            if confidence is None:
                confidence = 0.0

            alert = Alert(
                rule=OFFLINE,
                device_id=device_id,
                window_id=_text(item.get("window_id")) or "",
                room=room,
                point=point,
                zone=zone,
                confidence=confidence,
                detected_at=_iso_z(now),
                message=(
                    f"Dispositivo sin señal desde "
                    f"{_text(item.get('updated_at')) or '?'}; "
                    f"última ubicación {room or '?'} "
                    f"punto {point if point is not None else '?'}."
                ),
            )
            try:
                if self._dispatch(alert, now):
                    published += 1
                else:
                    skipped += 1
            except Exception as exc:
                errors.append(f"{alert.key}: {exc}")

        return OfflineResult(
            scanned=scanned,
            published=published,
            skipped=skipped,
            errors=tuple(errors),
        )

    def scan_offline(self) -> OfflineResult:
        return self.handle_offline(self._store.scan_devices())

    def _dispatch(self, alert: Alert, now: datetime) -> bool:
        if not self._store.claim(
            alert.key,
            now,
            self._config.cooldown_seconds,
        ):
            return False
        try:
            self._notifier.publish(alert)
        except Exception:
            try:
                self._store.release(alert.key)
            except Exception:
                LOGGER.exception("failed to release alert claim %s", alert.key)
            raise
        return True


def _record_id(record: Mapping[str, Any]) -> str | None:
    dynamodb = record.get("dynamodb")
    if isinstance(dynamodb, Mapping):
        value = dynamodb.get("SequenceNumber")
        if value:
            return str(value)
    value = record.get("eventID")
    return str(value) if value else None
