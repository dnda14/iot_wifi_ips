"""Weighted k-NN localizer with the same semantics as the legacy fog server."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Mapping

from .models import Fingerprint, FingerprintReference, KnnConfig, Prediction
from .preprocess import normalize_bssid


class KnnModel:
    """Predict a room/point from RSSI signals using a fingerprint."""

    def __init__(
        self,
        fingerprint: Fingerprint,
        config: KnnConfig | None = None,
    ) -> None:
        self.fingerprint = fingerprint
        self.config = config or KnnConfig()

    def predict(self, signals: Mapping[str, float]) -> Prediction | None:
        cleaned: dict[str, float] = {}
        for bssid, value in signals.items():
            normalized = normalize_bssid(bssid)
            try:
                rssi = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"invalid rssi for {normalized}") from exc
            if not math.isfinite(rssi):
                raise ValueError(f"non-finite rssi for {normalized}")
            cleaned[normalized] = rssi

        candidates: list[tuple[float, FingerprintReference]] = []
        for reference in self.fingerprint.references:
            overlap = [
                (value, reference.signals[bssid])
                for bssid, value in cleaned.items()
                if bssid in reference.signals
                and reference.signals[bssid] > self.config.absent
            ]
            if len(overlap) < self.config.min_aps:
                continue
            distance = math.sqrt(
                sum((signal - expected) ** 2 for signal, expected in overlap)
                / len(overlap)
            )
            candidates.append((distance, reference))

        if not candidates:
            return None

        candidates.sort(key=lambda pair: pair[0])
        votes: defaultdict[tuple[str, int, str], float] = defaultdict(float)
        for distance, reference in candidates[: self.config.k]:
            key = (reference.room, reference.point, reference.zone)
            votes[key] += 1.0 / (distance + 0.001)

        (room, point, zone), strength = max(votes.items(), key=lambda pair: pair[1])
        return Prediction(
            status="estimated",
            room=room,
            point=point,
            zone=zone,
            confidence=round(strength / sum(votes.values()), 3),
            aps=len(cleaned),
            neighbors=min(self.config.k, len(candidates)),
        )
