#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_DIR="$ROOT/cloud/terraform"
TMP="$(mktemp -d)"
ALERT_TABLE=""
WINDOWS_TABLE=""
DEVICES_TABLE=""
DEVICE=""
WINDOW_IDS=()
ALERT_KEYS=()

PROFILE="$(terraform -chdir="$TF_DIR" output -raw aws_profile 2>/dev/null || true)"
if [[ -n "$PROFILE" && "$PROFILE" != "null" ]]; then
  AWS=(aws --profile "$PROFILE")
else
  AWS=(aws)
fi

cleanup() {
  if [[ -n "$ALERT_TABLE" && ${#ALERT_KEYS[@]} -gt 0 ]]; then
    for key in "${ALERT_KEYS[@]}"; do
      "${AWS[@]}" dynamodb delete-item \
        --table-name "$ALERT_TABLE" \
        --key "{\"alert_key\":{\"S\":\"$key\"}}" >/dev/null 2>&1 || true
    done
  fi
  if [[ -n "$WINDOWS_TABLE" && ${#WINDOW_IDS[@]} -gt 0 ]]; then
    for window_id in "${WINDOW_IDS[@]}"; do
      "${AWS[@]}" dynamodb delete-item \
        --table-name "$WINDOWS_TABLE" \
        --key "{\"window_id\":{\"S\":\"$window_id\"}}" >/dev/null 2>&1 || true
    done
  fi
  if [[ -n "$DEVICES_TABLE" && -n "$DEVICE" ]]; then
    "${AWS[@]}" dynamodb delete-item \
      --table-name "$DEVICES_TABLE" \
      --key "{\"device_id\":{\"S\":\"$DEVICE\"}}" >/dev/null 2>&1 || true
  fi
  rm -rf "$TMP"
}
trap cleanup EXIT

"${AWS[@]}" sts get-caller-identity >/dev/null

TOKEN="$(terraform -chdir="$TF_DIR" output -raw api_token)"
INGEST="$(terraform -chdir="$TF_DIR" output -raw ingest_url)"
ALERT_TABLE="$(terraform -chdir="$TF_DIR" output -raw alert_state_table)"
WINDOWS_TABLE="$(terraform -chdir="$TF_DIR" output -raw windows_table)"
DEVICES_TABLE="$(terraform -chdir="$TF_DIR" output -raw devices_table)"
ALERTS_FN="$(terraform -chdir="$TF_DIR" output -raw alerts_function_name)"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEVICE="e2e-alert-${STAMP}-$$"
LOW_WINDOW="w-${DEVICE}-low"
ZONE_WINDOW="w-${DEVICE}-zone"
WINDOW_IDS=("$LOW_WINDOW" "$ZONE_WINDOW")
ALERT_KEYS=(
  "$DEVICE#low_confidence"
  "$DEVICE#unauthorized_zone"
)

python3 - "$TMP/low.json" "$TMP/zone.json" "$DEVICE" "$LOW_WINDOW" "$ZONE_WINDOW" <<'PY'
import json
import sys
from datetime import datetime, timedelta, timezone

low_path, zone_path, device, low_window, zone_window = sys.argv[1:]
end = datetime.now(timezone.utc).replace(microsecond=0)
start = end - timedelta(seconds=15)


def payload(window_id, confidence, zone, point):
    return {
        "window_id": window_id,
        "device_id": device,
        "session_id": f"session-{device}",
        "window_start": start.isoformat().replace("+00:00", "Z"),
        "window_end": end.isoformat().replace("+00:00", "Z"),
        "model_version": "knn-v1",
        "fingerprint_version": "v1",
        "prediction": {
            "status": "estimated",
            "room": "301",
            "point": point,
            "zone": zone,
            "confidence": confidence,
        },
        "readings_agg": [
            {
                "bssid": "30:b5:c2:ef:3e:f0",
                "rssi_mean": -55.0,
                "rssi_std": 1.5,
                "samples": 3,
            },
            {
                "bssid": "70:0b:01:ef:f6:26",
                "rssi_mean": -62.0,
                "rssi_std": 1.0,
                "samples": 2,
            },
        ],
        "metrics": {
            "raw_bytes": 10,
            "sent_bytes": 100,
            "readings_raw": 5,
            "readings_agg": 2,
        },
    }


with open(low_path, "w", encoding="utf-8") as handle:
    json.dump(payload(low_window, 0.3, "interior", 1), handle)

with open(zone_path, "w", encoding="utf-8") as handle:
    json.dump(payload(zone_window, 0.9, "pasillo", 10), handle)
PY

post() {
  local body="$1"
  local label="$2"
  local code
  code="$(curl -sS -o "$TMP/response.json" -w '%{http_code}' \
    -X POST "$INGEST" \
    -H "Authorization: Bearer $TOKEN" \
    -H 'content-type: application/json' \
    --data @"$body")"
  if [[ "$code" != "201" ]]; then
    echo "FAIL $label: expected 201, got $code"
    cat "$TMP/response.json"
    exit 1
  fi
  echo "PASS $label ($code)"
}

wait_for_mapping() {
  local state
  for _ in $(seq 1 30); do
    state="$("${AWS[@]}" lambda list-event-source-mappings \
      --function-name "$ALERTS_FN" \
      --query 'EventSourceMappings[0].State' \
      --output text 2>/dev/null || true)"
    if [[ "$state" == "Enabled" ]]; then
      return 0
    fi
    sleep 1
  done
  return 1
}

wait_for_alert() {
  local key="$1"
  local value
  for _ in $(seq 1 30); do
    value="$("${AWS[@]}" dynamodb get-item \
      --table-name "$ALERT_TABLE" \
      --key "{\"alert_key\":{\"S\":\"$key\"}}" \
      --query 'Item.alert_key.S' \
      --output text 2>/dev/null || true)"
    if [[ -n "$value" && "$value" != "None" ]]; then
      return 0
    fi
    sleep 1
  done
  return 1
}

if wait_for_mapping; then
  echo "PASS stream mapping enabled"
else
  echo "FAIL stream mapping not enabled"
  exit 1
fi

post "$TMP/low.json" "low confidence window"
post "$TMP/zone.json" "unauthorized zone window"

for key in "${ALERT_KEYS[@]}"; do
  if wait_for_alert "$key"; then
    echo "PASS alert state $key"
  else
    echo "FAIL alert state $key"
    exit 1
  fi
done

echo "E2E alerts: PASS"
