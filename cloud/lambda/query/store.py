"""DynamoDB adapter for dashboard queries."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class DynamoQueryStore:
    """Read latest devices and window history from DynamoDB."""

    def __init__(self, windows_table: Any, devices_table: Any) -> None:
        self._windows = windows_table
        self._devices = devices_table

    def list_devices(self) -> list[Mapping[str, Any]]:
        items: list[Mapping[str, Any]] = []
        request: dict[str, Any] = {"Limit": 100}
        while True:
            response = self._devices.scan(**request)
            items.extend(response.get("Items", []))
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                return items
            request["ExclusiveStartKey"] = last_key

    def get_latest(self, device_id: str) -> Mapping[str, Any] | None:
        response = self._devices.get_item(
            Key={"device_id": device_id},
            ConsistentRead=True,
        )
        item = response.get("Item")
        if isinstance(item, Mapping):
            return item

        history = self.get_history(device_id, 1)
        return history[0] if history else None

    def get_history(
        self,
        device_id: str,
        limit: int,
    ) -> list[Mapping[str, Any]]:
        response = self._windows.query(
            IndexName="device_id-window_start",
            KeyConditionExpression="#device_id = :device_id",
            ExpressionAttributeNames={"#device_id": "device_id"},
            ExpressionAttributeValues={":device_id": device_id},
            ScanIndexForward=False,
            Limit=limit,
        )
        return list(response.get("Items", []))
