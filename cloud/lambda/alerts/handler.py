"""AWS Lambda entry point for DynamoDB Streams alerts."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from boto3.dynamodb.types import TypeDeserializer

from alerts.runtime import get_service

LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)

_DESERIALIZER = TypeDeserializer()


def _deserialize(image: Mapping[str, Any]) -> Mapping[str, Any]:
    return {
        str(key): _DESERIALIZER.deserialize(value)
        for key, value in image.items()
    }


def _record_id(record: Mapping[str, Any]) -> str | None:
    dynamodb = record.get("dynamodb")
    if isinstance(dynamodb, Mapping):
        value = dynamodb.get("SequenceNumber")
        if value:
            return str(value)
    value = record.get("eventID")
    return str(value) if value else None


def _all_failures(event: Mapping[str, Any]) -> list[dict[str, str]]:
    records = event.get("Records") if isinstance(event, Mapping) else None
    if not isinstance(records, list):
        return []
    failures: list[dict[str, str]] = []
    for record in records:
        if not isinstance(record, Mapping):
            continue
        record_id = _record_id(record)
        if record_id is not None:
            failures.append({"itemIdentifier": record_id})
    return failures


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        result = get_service().handle_stream(
            event,
            deserialize=_deserialize,
        )
        LOGGER.info(
            "alerts processed=%s published=%s skipped=%s failures=%s errors=%s",
            result.processed,
            result.published,
            result.skipped,
            len(result.failures),
            len(result.errors),
        )
        if result.errors:
            LOGGER.warning("alert errors: %s", "; ".join(result.errors))
        return {
            "batchItemFailures": [
                {"itemIdentifier": record_id}
                for record_id in result.failures
            ]
        }
    except Exception:
        LOGGER.exception("unhandled alerts error")
        return {"batchItemFailures": _all_failures(event)}
