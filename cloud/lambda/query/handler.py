"""AWS Lambda entry point for dashboard queries."""

from __future__ import annotations

import logging
import os
from typing import Any

import boto3

from query.service import QueryService
from query.store import DynamoQueryStore
from shared.ips_core import ApiResponse

LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)

_SERVICE: QueryService | None = None


def _build_service() -> QueryService:
    token = os.environ.get("API_TOKEN", "")
    if not token:
        raise RuntimeError("API_TOKEN is not configured")
    resource = boto3.resource("dynamodb")
    windows_table = resource.Table(os.environ["WINDOWS_TABLE"])
    devices_table = resource.Table(os.environ["DEVICES_TABLE"])
    return QueryService(DynamoQueryStore(windows_table, devices_table), token)


def _get_service() -> QueryService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = _build_service()
    return _SERVICE


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        response = _get_service().handle(event)
    except Exception:
        LOGGER.exception("unhandled query error")
        response = ApiResponse(
            status_code=500,
            body={"error": "internal error", "code": "internal_error"},
        )
    return response.as_lambda_response()
