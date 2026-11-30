"""Shared IPS core: fingerprint loading, aggregation, k-NN and API contracts."""

from .api import ApiResponse, InMemoryWindowStore, WindowStore, handle_window
from .fingerprint import BSSID_REGEX, METADATA, FingerprintError, load_fingerprint
from .idempotency import canonical_json, content_hash, idempotency_decision
from .knn import KnnModel
from .models import Fingerprint, FingerprintReference, KnnConfig, Prediction
from .preprocess import (
    AggregatedReading,
    aggregate_readings,
    normalize_bssid,
    signals_from_aggregated,
    signals_from_raw,
)
from .validation import (
    ValidationError,
    check_token,
    extract_bearer_token,
    validate_window,
)

__all__ = [
    "ApiResponse",
    "AggregatedReading",
    "BSSID_REGEX",
    "Fingerprint",
    "FingerprintError",
    "FingerprintReference",
    "InMemoryWindowStore",
    "KnnConfig",
    "KnnModel",
    "METADATA",
    "Prediction",
    "ValidationError",
    "WindowStore",
    "aggregate_readings",
    "canonical_json",
    "check_token",
    "content_hash",
    "extract_bearer_token",
    "handle_window",
    "idempotency_decision",
    "load_fingerprint",
    "normalize_bssid",
    "signals_from_aggregated",
    "signals_from_raw",
    "validate_window",
]
