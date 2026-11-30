"""AWS Lambda entry point for scheduled offline-device alerts."""

from __future__ import annotations

import logging
from typing import Any

from alerts.runtime import get_service

LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        result = get_service().scan_offline()
        LOGGER.info(
            "offline scanned=%s published=%s skipped=%s errors=%s",
            result.scanned,
            result.published,
            result.skipped,
            len(result.errors),
        )
        if result.errors:
            LOGGER.warning("offline errors: %s", "; ".join(result.errors))
        return {
            "scanned": result.scanned,
            "published": result.published,
            "skipped": result.skipped,
            "errors": list(result.errors),
        }
    except Exception:
        LOGGER.exception("unhandled offline alerts error")
        raise
