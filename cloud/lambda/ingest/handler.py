"""AWS Lambda entry point for POST /api/v1/windows."""

from __future__ import annotations

import logging
import os
from typing import Any

import boto3

from ingest.service import IngestService
from ingest.store import DynamoIngestStore
from shared.ips_core import ApiResponse

LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)

_SERVICE: IngestService | None = None


def _build_service() -> IngestService:
    token = os.environ.get("API_TOKEN", "")
    if not token:
        raise RuntimeError("API_TOKEN is not configured")
    resource = boto3.resource("dynamodb")
    windows_table = resource.Table(os.environ["WINDOWS_TABLE"])
    devices_table = resource.Table(os.environ["DEVICES_TABLE"])
    ttl_days = int(os.environ.get("WINDOW_TTL_DAYS", "90"))
    return IngestService(
        DynamoIngestStore(windows_table, devices_table),
        token,
        ttl_seconds=ttl_days * 24 * 60 * 60,
    )


def _get_service() -> IngestService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = _build_service()
    return _SERVICE


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        response = _get_service().handle(event)
    except Exception:
        LOGGER.exception("unhandled ingest error")
        response = ApiResponse(
            status_code=500,
            body={"error": "internal error", "code": "internal_error"},
        )
    return response.as_lambda_response()
