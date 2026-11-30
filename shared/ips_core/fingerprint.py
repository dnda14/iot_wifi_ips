"""Loader and validation for versioned fingerprint CSV files."""

from __future__ import annotations

import csv
import math
import re
from pathlib import Path

from .models import Fingerprint, FingerprintReference

BSSID_REGEX = re.compile(r"^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$")

METADATA = {
    "archivo",
    "ubicacion",
    "salon",
    "punto",
    "zona",
    "fila",
    "columna",
    "x",
    "y",
    "scan_id",
    "timestamp_inicio_ms",
    "cantidad_escaneos",
}

_REQUIRED_COLUMNS = ("salon", "punto")


class FingerprintError(ValueError):
    """Raised when a fingerprint CSV cannot be loaded safely."""


def _normalize_header(name: str | None) -> str:
    return (name or "").strip().lower()


def load_fingerprint(
    path: str | Path,
    *,
    version: str = "v1",
    model: str = "knn-v1",
) -> Fingerprint:
    """Load a fingerprint CSV, rejecting malformed structure and values."""
    file_path = Path(path)
    if not file_path.is_file():
        raise FingerprintError(f"fingerprint file not found: {file_path}")

    with file_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        if not fields:
            raise FingerprintError(f"fingerprint file has no header: {file_path}")

        header_map = {field: _normalize_header(field) for field in fields}
        normalized_headers = set(header_map.values())

        missing = [name for name in _REQUIRED_COLUMNS if name not in normalized_headers]
        if missing:
            raise FingerprintError(
                f"fingerprint is missing required columns {missing}: {file_path}"
            )

        bssid_columns: list[str] = []
        seen_bssids: set[str] = set()
        for field in fields:
            normalized = header_map[field]
            if normalized in METADATA or not BSSID_REGEX.fullmatch(normalized):
                continue
            if normalized not in seen_bssids:
                seen_bssids.add(normalized)
                bssid_columns.append(normalized)

        if not bssid_columns:
            raise FingerprintError(f"fingerprint has no BSSID columns: {file_path}")

        references: list[FingerprintReference] = []
        for line_number, row in enumerate(reader, start=2):
            values: dict[str, str | None] = {}
            for key, value in row.items():
                if key is None:
                    continue
                values[header_map.get(key, _normalize_header(key))] = value

            if not any((value or "").strip() for value in values.values()):
                continue

            room = (values.get("salon") or "").strip()
            if not room:
                raise FingerprintError(f"empty salon at line {line_number}")

            raw_point = (values.get("punto") or "").strip()
            try:
                point = int(raw_point)
            except ValueError as exc:
                raise FingerprintError(
                    f"invalid punto at line {line_number}: {raw_point!r}"
                ) from exc

            signals: dict[str, float] = {}
            for bssid in bssid_columns:
                raw_value = values.get(bssid)
                if raw_value is None or not str(raw_value).strip():
                    continue
                try:
                    value = float(str(raw_value).strip())
                except ValueError as exc:
                    raise FingerprintError(
                        f"invalid RSSI for {bssid} at line {line_number}"
                    ) from exc
                if not math.isfinite(value):
                    raise FingerprintError(
                        f"non-finite RSSI for {bssid} at line {line_number}"
                    )
                signals[bssid] = value

            references.append(
                FingerprintReference(
                    room=room,
                    point=point,
                    zone=(values.get("zona") or "").strip(),
                    x=(values.get("x") or "").strip(),
                    y=(values.get("y") or "").strip(),
                    signals=signals,
                )
            )

    if not references:
        raise FingerprintError(f"fingerprint has no reference rows: {file_path}")

    return Fingerprint(
        version=version,
        references=tuple(references),
        bssids=frozenset(bssid_columns),
        model=model,
        source=str(file_path),
    )
