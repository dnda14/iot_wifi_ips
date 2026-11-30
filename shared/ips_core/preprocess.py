"""Aggregation of raw RSSI readings into the cloud contract."""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .fingerprint import BSSID_REGEX


def normalize_bssid(value: str) -> str:
    """Return a lowercase BSSID or raise ``ValueError``."""
    if not isinstance(value, str):
        raise ValueError("bssid must be a string")
    bssid = value.strip().lower()
    if not BSSID_REGEX.fullmatch(bssid):
        raise ValueError(f"invalid bssid: {value!r}")
    return bssid


@dataclass(frozen=True, slots=True)
class AggregatedReading:
    """Per-BSSID summary sent to the cloud instead of raw readings."""

    bssid: str
    rssi_mean: float
    rssi_std: float
    samples: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "bssid", normalize_bssid(self.bssid))
        try:
            mean = float(self.rssi_mean)
            std = float(self.rssi_std)
        except (TypeError, ValueError) as exc:
            raise ValueError("rssi_mean and rssi_std must be numbers") from exc
        if not math.isfinite(mean) or not -120.0 <= mean <= 0.0:
            raise ValueError("rssi_mean must be finite and between -120 and 0")
        if not math.isfinite(std) or std < 0.0:
            raise ValueError("rssi_std must be finite and non-negative")
        if isinstance(self.samples, bool) or not isinstance(self.samples, int) or self.samples < 1:
            raise ValueError("samples must be a positive integer")
        object.__setattr__(self, "rssi_mean", mean)
        object.__setattr__(self, "rssi_std", std)

    def to_dict(self) -> dict[str, object]:
        return {
            "bssid": self.bssid,
            "rssi_mean": self.rssi_mean,
            "rssi_std": self.rssi_std,
            "samples": self.samples,
        }


def _coerce_raw(item: object) -> tuple[str, float]:
    if isinstance(item, Mapping):
        bssid = item.get("bssid", item.get("router_bssid"))
        rssi = item.get("rssi", item.get("rssi_mean"))
    elif isinstance(item, (tuple, list)) and len(item) == 2:
        bssid, rssi = item
    else:
        raise ValueError("each reading must be a mapping or a (bssid, rssi) pair")

    normalized = normalize_bssid(bssid)  # type: ignore[arg-type]
    try:
        value = float(rssi)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError("rssi must be a number") from exc
    if not math.isfinite(value) or not -120.0 <= value <= 0.0:
        raise ValueError("rssi must be finite and between -120 and 0")
    return normalized, value


def aggregate_readings(readings: Iterable[object]) -> list[AggregatedReading]:
    """Group raw readings by BSSID and compute mean, std and sample count."""
    groups: dict[str, list[float]] = {}
    for item in readings:
        bssid, rssi = _coerce_raw(item)
        groups.setdefault(bssid, []).append(rssi)

    aggregated: list[AggregatedReading] = []
    for bssid in sorted(groups):
        values = groups[bssid]
        aggregated.append(
            AggregatedReading(
                bssid=bssid,
                rssi_mean=round(statistics.fmean(values), 3),
                rssi_std=round(statistics.pstdev(values), 3),
                samples=len(values),
            )
        )
    return aggregated


def signals_from_aggregated(readings: Iterable[object]) -> dict[str, float]:
    """Build the k-NN signal map from already aggregated readings."""
    signals: dict[str, float] = {}
    for item in readings:
        if isinstance(item, AggregatedReading):
            reading = item
        elif isinstance(item, Mapping):
            reading = AggregatedReading(
                bssid=item.get("bssid"),  # type: ignore[arg-type]
                rssi_mean=item.get("rssi_mean"),  # type: ignore[arg-type]
                rssi_std=item.get("rssi_std", 0.0),  # type: ignore[arg-type]
                samples=item.get("samples", 1),  # type: ignore[arg-type]
            )
        else:
            raise ValueError("each aggregated reading must be a mapping or AggregatedReading")
        if reading.bssid in signals:
            raise ValueError(f"duplicate bssid in aggregated readings: {reading.bssid}")
        signals[reading.bssid] = reading.rssi_mean
    return signals


def signals_from_raw(readings: Iterable[object]) -> dict[str, float]:
    """Aggregate raw readings and return their per-BSSID means."""
    return {item.bssid: item.rssi_mean for item in aggregate_readings(readings)}
