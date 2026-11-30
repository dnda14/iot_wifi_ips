"""Data models shared by the fog node and the cloud Lambdas."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping


@dataclass(frozen=True, slots=True)
class KnnConfig:
    """Parameters of the weighted k-NN localizer."""

    k: int = 3
    min_aps: int = 2
    absent: float = -100.0

    def __post_init__(self) -> None:
        if isinstance(self.k, bool) or not isinstance(self.k, int) or self.k < 1:
            raise ValueError("k must be a positive integer")
        if isinstance(self.min_aps, bool) or not isinstance(self.min_aps, int) or self.min_aps < 1:
            raise ValueError("min_aps must be a positive integer")


@dataclass(frozen=True, slots=True)
class FingerprintReference:
    """One calibrated room/point with its expected RSSI per BSSID."""

    room: str
    point: int
    zone: str = ""
    x: str = ""
    y: str = ""
    signals: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.room, str) or not self.room.strip():
            raise ValueError("room must be a non-empty string")
        if isinstance(self.point, bool) or not isinstance(self.point, int) or self.point < 1:
            raise ValueError("point must be a positive integer")
        object.__setattr__(self, "signals", dict(self.signals))


@dataclass(frozen=True, slots=True)
class Fingerprint:
    """A versioned set of calibration references."""

    version: str
    references: tuple[FingerprintReference, ...]
    bssids: frozenset[str]
    model: str = "knn-v1"
    source: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("version must be a non-empty string")
        object.__setattr__(self, "references", tuple(self.references))
        object.__setattr__(self, "bssids", frozenset(self.bssids))


@dataclass(frozen=True, slots=True)
class Prediction:
    """Location estimate produced by the fog or by batch evaluation."""

    status: str
    room: str | None
    point: int | None
    zone: str | None
    confidence: float
    aps: int
    neighbors: int

    def __post_init__(self) -> None:
        if self.status not in {"estimated", "unknown"}:
            raise ValueError("status must be 'estimated' or 'unknown'")
        if self.status == "estimated":
            if not isinstance(self.room, str) or not self.room.strip():
                raise ValueError("room is required for an estimated prediction")
            if isinstance(self.point, bool) or not isinstance(self.point, int) or self.point < 1:
                raise ValueError("point is required for an estimated prediction")
            if not isinstance(self.zone, str) or not self.zone.strip():
                raise ValueError("zone is required for an estimated prediction")
        confidence = float(self.confidence)
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        if isinstance(self.aps, bool) or not isinstance(self.aps, int) or self.aps < 0:
            raise ValueError("aps must be a non-negative integer")
        if isinstance(self.neighbors, bool) or not isinstance(self.neighbors, int) or self.neighbors < 0:
            raise ValueError("neighbors must be a non-negative integer")
        object.__setattr__(self, "confidence", confidence)

    @classmethod
    def unknown(cls, *, aps: int = 0, neighbors: int = 0) -> "Prediction":
        return cls(
            status="unknown",
            room=None,
            point=None,
            zone=None,
            confidence=0.0,
            aps=aps,
            neighbors=neighbors,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "room": self.room,
            "point": self.point,
            "zone": self.zone,
            "confidence": self.confidence,
            "aps": self.aps,
            "neighbors": self.neighbors,
        }
