"""DynamoDB adapter for cloud window ingestion."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

LOGGER = logging.getLogger(__name__)


def _dynamo(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, Mapping):
        return {key: _dynamo(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_dynamo(item) for item in value]
    return value


def _is_conditional_failure(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if not isinstance(response, Mapping):
        return False
    error = response.get("Error")
    return (
        isinstance(error, Mapping)
        and error.get("Code") == "ConditionalCheckFailedException"
    )


class DynamoIngestStore:
    """Persist windows and update the latest device view."""

    def __init__(self, windows_table: Any, devices_table: Any) -> None:
        self._windows = windows_table
        self._devices = devices_table

    def get(self, window_id: str) -> Mapping[str, Any] | None:
        response = self._windows.get_item(
            Key={"window_id": window_id},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return item if isinstance(item, Mapping) else None

    def create(self, item: Mapping[str, Any], content_hash: str) -> bool:
        record = _dynamo(dict(item))
        record.setdefault("content_hash", content_hash)
        try:
            self._windows.put_item(
                Item=record,
                ConditionExpression="attribute_not_exists(#window_id)",
                ExpressionAttributeNames={"#window_id": "window_id"},
            )
            return True
        except Exception as exc:
            if _is_conditional_failure(exc):
                return False
            raise

    def update_latest(self, payload: Mapping[str, Any]) -> None:
        names = {
            "#did": "device_id",
            "#wid": "window_id",
            "#sid": "session_id",
            "#ws": "window_start",
            "#we": "window_end",
            "#mv": "model_version",
            "#fv": "fingerprint_version",
            "#pred": "prediction",
            "#ua": "updated_at",
        }
        values = _dynamo(
            {
                ":wid": payload["window_id"],
                ":sid": payload["session_id"],
                ":ws": payload["window_start"],
                ":we": payload["window_end"],
                ":mv": payload["model_version"],
                ":fv": payload["fingerprint_version"],
                ":pred": payload["prediction"],
                ":ua": payload["window_end"],
            }
        )
        try:
            self._devices.update_item(
                Key={"device_id": payload["device_id"]},
                UpdateExpression=(
                    "SET #wid = :wid, #sid = :sid, #ws = :ws, #we = :we, "
                    "#mv = :mv, #fv = :fv, #pred = :pred, #ua = :ua"
                ),
                ConditionExpression="attribute_not_exists(#did) OR #we < :we",
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
        except Exception as exc:
            if _is_conditional_failure(exc):
                return
            LOGGER.exception(
                "failed to update devices_latest for %s",
                payload.get("device_id"),
            )
