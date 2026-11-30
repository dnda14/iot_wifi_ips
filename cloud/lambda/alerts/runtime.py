"""Runtime wiring for the alert Lambdas."""

from __future__ import annotations

import os

import boto3

from alerts.service import AlertConfig, AlertService
from alerts.store import DynamoAlertStore, SnsNotifier

_SERVICE: AlertService | None = None


def _allowed_zones() -> frozenset[str]:
    raw = os.environ.get("ALERT_ALLOWED_ZONES", "interior")
    return frozenset(
        item.strip().lower()
        for item in raw.split(",")
        if item.strip()
    )


def _build_service() -> AlertService:
    resource = boto3.resource("dynamodb")
    alert_table = resource.Table(os.environ["ALERT_STATE_TABLE"])
    devices_table = resource.Table(os.environ["DEVICES_TABLE"])
    config = AlertConfig(
        confidence_threshold=float(
            os.environ.get("ALERT_CONFIDENCE_THRESHOLD", "0.5")
        ),
        allowed_zones=_allowed_zones(),
        cooldown_seconds=int(
            os.environ.get("ALERT_COOLDOWN_SECONDS", "300")
        ),
        offline_threshold_seconds=int(
            os.environ.get("OFFLINE_THRESHOLD_SECONDS", "600")
        ),
    )
    notifier = SnsNotifier(
        boto3.client("sns"),
        os.environ["ALERTS_TOPIC_ARN"],
    )
    return AlertService(
        DynamoAlertStore(alert_table, devices_table),
        notifier,
        config,
    )


def get_service() -> AlertService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = _build_service()
    return _SERVICE
