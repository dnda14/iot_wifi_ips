"""Deterministic hashing and idempotency decisions for window ingestion."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """Serialize a value deterministically for hashing."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def content_hash(value: Any) -> str:
    """Return the SHA-256 of the canonical JSON representation."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def idempotency_decision(
    existing_hash: str | None,
    incoming_hash: str,
) -> str:
    """Return ``create``, ``duplicate`` or ``conflict``."""
    if existing_hash is None:
        return "create"
    if hmac.compare_digest(existing_hash, incoming_hash):
        return "duplicate"
    return "conflict"
