#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_DIR="$ROOT/cloud/terraform"
TMP="$(mktemp -d)"
WINDOWS_TABLE=""
DEVICES_TABLE=""
WINDOW=""
DEVICE=""

PROFILE="$(terraform -chdir="$TF_DIR" output -raw aws_profile 2>/dev/null || true)"
if [[ -n "$PROFILE" && "$PROFILE" != "null" ]]; then
  AWS=(aws --profile "$PROFILE")
else
  AWS=(aws)
fi

cleanup() {
  if [[ -n "$WINDOWS_TABLE" && -n "$WINDOW" ]]; then
    "${AWS[@]}" dynamodb delete-item \
      --table-name "$WINDOWS_TABLE" \
      --key "{\"window_id\":{\"S\":\"$WINDOW\"}}" >/dev/null 2>&1 || true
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
DEVICES_URL="$(terraform -chdir="$TF_DIR" output -raw devices_url)"
WINDOWS_TABLE="$(terraform -chdir="$TF_DIR" output -raw windows_table)"
DEVICES_TABLE="$(terraform -chdir="$TF_DIR" output -raw devices_table)"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEVICE="e2e-${STAMP}-$$"
WINDOW="w-${DEVICE}-0001"

python3 - "$TMP/window.json" "$DEVICE" "$WINDOW" <<'PY'
import json
import sys
from datetime import datetime, timedelta, timezone

path, device, window = sys.argv[1:]
end = datetime.now(timezone.utc).replace(microsecond=0)
start = end - timedelta(seconds=15)
payload = {
    "window_id": window,
    "device_id": device,
    "session_id": f"session-{device}",
    "window_start": start.isoformat().replace("+00:00", "Z"),
    "window_end": end.isoformat().replace("+00:00", "Z"),
    "model_version": "knn-v1",
    "fingerprint_version": "v1",
    "prediction": {
        "status": "estimated",
        "room": "301",
        "point": 1,
        "zone": "interior",
        "confidence": 0.9,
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
with open(path, "w", encoding="utf-8") as handle:
    json.dump(payload, handle)
PY

python3 - "$TMP/window.json" "$TMP/conflict.json" "$TMP/single.json" "$TMP/unknown.json" <<'PY'
import json
import sys

source, conflict_path, single_path, unknown_path = sys.argv[1:]
with open(source, encoding="utf-8") as handle:
    payload = json.load(handle)

conflict = json.loads(json.dumps(payload))
conflict["prediction"]["confidence"] = 0.8
with open(conflict_path, "w", encoding="utf-8") as handle:
    json.dump(conflict, handle)

single = json.loads(json.dumps(payload))
single["window_id"] = payload["window_id"] + "-single"
single["readings_agg"] = single["readings_agg"][:1]
with open(single_path, "w", encoding="utf-8") as handle:
    json.dump(single, handle)

unknown = json.loads(json.dumps(payload))
unknown["window_id"] = payload["window_id"] + "-unknown"
unknown["prediction"] = {
    "status": "unknown",
    "room": None,
    "point": None,
    "zone": None,
    "confidence": None,
}
with open(unknown_path, "w", encoding="utf-8") as handle:
    json.dump(unknown, handle)
PY

post() {
  local body="$1"
  local expected="$2"
  local label="$3"
  local code
  code="$(curl -sS -o "$TMP/response.json" -w '%{http_code}' \
    -X POST "$INGEST" \
    -H "Authorization: Bearer $TOKEN" \
    -H 'content-type: application/json' \
    --data @"$body")"
  if [[ "$code" != "$expected" ]]; then
    echo "FAIL $label: expected $expected, got $code"
    cat "$TMP/response.json"
    exit 1
  fi
  echo "PASS $label ($code)"
}

get() {
  local url="$1"
  local expected="$2"
  local label="$3"
  local code
  code="$(curl -sS -o "$TMP/response.json" -w '%{http_code}' \
    "$url" -H "Authorization: Bearer $TOKEN")"
  if [[ "$code" != "$expected" ]]; then
    echo "FAIL $label: expected $expected, got $code"
    cat "$TMP/response.json"
    exit 1
  fi
  echo "PASS $label ($code)"
}

post "$TMP/window.json" 201 "ingest create"
post "$TMP/window.json" 200 "ingest duplicate"
post "$TMP/conflict.json" 409 "ingest conflict"
post "$TMP/single.json" 422 "ingest single AP"
post "$TMP/unknown.json" 422 "ingest unknown prediction"

code="$(curl -sS -o "$TMP/response.json" -w '%{http_code}' \
  -X POST "$INGEST" \
  -H 'content-type: application/json' \
  --data @"$TMP/window.json")"
[[ "$code" == "401" ]] || { echo "FAIL ingest unauthorized: got $code"; exit 1; }
echo "PASS ingest unauthorized (401)"

get "$DEVICES_URL" 200 "query devices"
python3 - "$TMP/response.json" "$DEVICE" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    body = json.load(handle)
device = sys.argv[2]
assert any(item.get("device_id") == device for item in body["devices"]), body
PY

get "$DEVICES_URL/$DEVICE/latest" 200 "query latest"
python3 - "$TMP/response.json" "$DEVICE" "$WINDOW" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    body = json.load(handle)
device, window = sys.argv[2:]
assert body["device_id"] == device, body
assert body["latest"]["window_id"] == window, body
PY

get "$DEVICES_URL/$DEVICE/history?limit=5" 200 "query history"
python3 - "$TMP/response.json" "$WINDOW" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    body = json.load(handle)
window = sys.argv[2]
assert body["count"] >= 1, body
assert body["windows"][0]["window_id"] == window, body
PY

echo "E2E cloud: PASS"
