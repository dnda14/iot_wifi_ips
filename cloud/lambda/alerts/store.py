"""DynamoDB and SNS adapters for cloud alerts."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from alerts.service import Alert


def _is_conditional_failure(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if not isinstance(response, Mapping):
        return False
    error = response.get("Error")
    return (
        isinstance(error, Mapping)
        and error.get("Code") == "ConditionalCheckFailedException"
    )


class DynamoAlertStore:
    """Persist alert cooldowns and scan the latest device view."""

    def __init__(self, alert_table: Any, devices_table: Any = None) -> None:
        self._alerts = alert_table
        self._devices = devices_table

    def claim(self, key: str, now: datetime, ttl_seconds: int) -> bool:
        now_epoch = int(now.timestamp())
        expires_at = now_epoch + int(ttl_seconds)
        try:
            self._alerts.update_item(
                Key={"alert_key": key},
                UpdateExpression="SET #sent = :now, #exp = :exp",
                ConditionExpression=(
                    "attribute_not_exists(#pk) OR #exp < :now"
                ),
                ExpressionAttributeNames={
                    "#pk": "alert_key",
                    "#sent": "last_sent_at",
                    "#exp": "expires_at",
                },
                ExpressionAttributeValues={
                    ":now": now_epoch,
                    ":exp": expires_at,
                },
            )
            return True
        except Exception as exc:
            if _is_conditional_failure(exc):
                return False
            raise

    def release(self, key: str) -> None:
        self._alerts.delete_item(Key={"alert_key": key})

    def scan_devices(self) -> list[Mapping[str, Any]]:
        if self._devices is None:
            raise RuntimeError("devices table is not configured")
        items: list[Mapping[str, Any]] = []
        request: dict[str, Any] = {"Limit": 100}
        while True:
            response = self._devices.scan(**request)
            items.extend(response.get("Items", []))
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                return items
            request["ExclusiveStartKey"] = last_key


class SnsNotifier:
    """Publish one alert as a JSON SNS message."""

    def __init__(self, client: Any, topic_arn: str) -> None:
        if not isinstance(topic_arn, str) or not topic_arn.strip():
            raise ValueError("topic_arn must be configured")
        self._client = client
        self._topic_arn = topic_arn

    def publish(self, alert: Alert) -> None:
        rule_label = {
            "device_connected": "Dispositivo Conectado",
            "zone_entered": "Cambio de Zona",
            "offline": "Dispositivo Desconectado",
            "low_confidence": "Baja Confianza",
            "unauthorized_zone": "Zona No Autorizada",
        }.get(alert.rule, alert.rule)
        subject = f"[IPS Alerta] {rule_label}: {alert.device_id}"[:100]
        self._client.publish(
            TopicArn=self._topic_arn,
            Subject=subject,
            Message=json.dumps(
                alert.to_dict(),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ),
        )
