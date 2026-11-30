import json
import os
from datetime import datetime, timezone


def lambda_handler(event, context):
    body = {
        "status": "ok",
        "service": "iot-wifi-ips-health",
        "project": os.environ.get("PROJECT_NAME", "iot-wifi-ips"),
        "environment": os.environ.get("ENVIRONMENT", "dev"),
        "windows_table": os.environ.get("WINDOWS_TABLE"),
        "devices_table": os.environ.get("DEVICES_TABLE"),
        "fingerprints_bucket": os.environ.get("FINGERPRINTS_BUCKET"),
        "request_id": getattr(context, "aws_request_id", None),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }
