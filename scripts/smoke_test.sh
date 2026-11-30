#!/usr/bin/env bash
set -uo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_DIR="$ROOT_DIR/cloud/terraform"
REGION="${AWS_REGION:-us-east-1}"
FAILED=0
TMP_FILE="$(mktemp)"
TMP_DOWNLOAD="$(mktemp)"
trap 'rm -f "$TMP_FILE" "$TMP_DOWNLOAD"' EXIT

pass() { printf 'PASS  %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1"; FAILED=$((FAILED + 1)); }
skip() { printf 'SKIP  %s\n' "$1"; }

tf_output() {
  terraform -chdir="$TF_DIR" output -raw "$1" 2>/dev/null
}

if [[ -z "${AWS_PROFILE:-}" ]]; then
  TF_PROFILE="$(tf_output aws_profile)"
  if [[ -n "$TF_PROFILE" ]]; then
    export AWS_PROFILE="$TF_PROFILE"
  fi
fi

if ! aws sts get-caller-identity --region "$REGION" >/dev/null 2>&1; then
  fail "Credenciales AWS no disponibles. Configura el perfil o las variables de entorno."
  exit 1
fi
pass "Credenciales AWS validas: $(aws sts get-caller-identity --region "$REGION" --query Account --output text)"

HEALTH_URL="$(tf_output health_url)"
if [[ -z "$HEALTH_URL" ]]; then
  fail "No hay salidas de Terraform. Ejecuta terraform apply primero."
  exit 1
fi

HTTP_CODE="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 15 "$HEALTH_URL" || true)"
if [[ "$HTTP_CODE" == "200" ]]; then
  pass "GET /health responde 200"
else
  fail "GET /health respondio $HTTP_CODE"
fi

FUNCTION_NAME="$(tf_output health_function_name)"
if aws lambda invoke \
  --region "$REGION" \
  --function-name "$FUNCTION_NAME" \
  --payload '{}' \
  --cli-binary-format raw-in-base64-out \
  "$TMP_FILE" >/dev/null 2>&1 \
  && python3 -c 'import json, sys; r = json.load(open(sys.argv[1])); b = json.loads(r["body"]); sys.exit(0 if r["statusCode"] == 200 and b["status"] == "ok" else 1)' "$TMP_FILE"; then
  pass "Invocacion directa de Lambda $FUNCTION_NAME"
else
  fail "No se pudo invocar la Lambda $FUNCTION_NAME"
fi

WINDOWS_TABLE="$(tf_output windows_table)"
ITEM_ID="smoke-$(date +%s)"
if aws dynamodb put-item \
  --region "$REGION" \
  --table-name "$WINDOWS_TABLE" \
  --item "{\"window_id\":{\"S\":\"$ITEM_ID\"},\"device_id\":{\"S\":\"smoke-device\"},\"window_start\":{\"S\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}}" >/dev/null 2>&1 \
  && [[ "$(aws dynamodb get-item --region "$REGION" --table-name "$WINDOWS_TABLE" --key "{\"window_id\":{\"S\":\"$ITEM_ID\"}}" --query 'Item.window_id.S' --output text 2>/dev/null)" == "$ITEM_ID" ]]; then
  aws dynamodb delete-item --region "$REGION" --table-name "$WINDOWS_TABLE" --key "{\"window_id\":{\"S\":\"$ITEM_ID\"}}" >/dev/null 2>&1
  pass "DynamoDB CRUD en $WINDOWS_TABLE"
else
  fail "DynamoDB CRUD en $WINDOWS_TABLE"
fi

STREAM_ENABLED="$(aws dynamodb describe-table --region "$REGION" --table-name "$WINDOWS_TABLE" --query 'Table.StreamSpecification.StreamEnabled' --output text 2>/dev/null)"
if [[ "$STREAM_ENABLED" == "True" ]]; then
  pass "DynamoDB Streams habilitado en $WINDOWS_TABLE"
else
  fail "DynamoDB Streams no habilitado en $WINDOWS_TABLE"
fi

ARTIFACTS_BUCKET="$(tf_output artifacts_bucket)"
S3_KEY="smoke/$(date +%s).txt"
printf 'smoke\n' > "$TMP_FILE"
if aws s3api put-object --region "$REGION" --bucket "$ARTIFACTS_BUCKET" --key "$S3_KEY" --body "$TMP_FILE" >/dev/null 2>&1 \
  && aws s3api get-object --region "$REGION" --bucket "$ARTIFACTS_BUCKET" --key "$S3_KEY" "$TMP_DOWNLOAD" >/dev/null 2>&1; then
  aws s3api delete-object --region "$REGION" --bucket "$ARTIFACTS_BUCKET" --key "$S3_KEY" >/dev/null 2>&1
  pass "S3 CRUD en $ARTIFACTS_BUCKET"
else
  fail "S3 CRUD en $ARTIFACTS_BUCKET"
fi

TOPIC_NAME="smoke-$(date +%s)"
TOPIC_ARN="$(aws sns create-topic --region "$REGION" --name "$TOPIC_NAME" --query TopicArn --output text 2>/dev/null || true)"
if [[ -n "$TOPIC_ARN" ]]; then
  aws sns delete-topic --region "$REGION" --topic-arn "$TOPIC_ARN" >/dev/null 2>&1
  pass "SNS crear/eliminar topic"
else
  fail "SNS crear topic"
fi

RULE_NAME="smoke-$(date +%s)"
if aws events put-rule --region "$REGION" --name "$RULE_NAME" --schedule-expression "rate(1 day)" --state DISABLED >/dev/null 2>&1; then
  aws events delete-rule --region "$REGION" --name "$RULE_NAME" >/dev/null 2>&1
  pass "EventBridge crear/eliminar regla"
else
  fail "EventBridge crear regla"
fi

DASHBOARD_URL="$(tf_output dashboard_url)"
if [[ "$DASHBOARD_URL" == "deshabilitado" ]]; then
  skip "Dashboard publico deshabilitado"
else
  DASHBOARD_CODE=""
  for _ in 1 2 3; do
    DASHBOARD_CODE="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 15 "$DASHBOARD_URL" || true)"
    [[ "$DASHBOARD_CODE" == "200" ]] && break
    sleep 2
  done
  if [[ "$DASHBOARD_CODE" == "200" ]]; then
    pass "Dashboard publico accesible: $DASHBOARD_URL"
  else
    fail "Dashboard publico no accesible ($DASHBOARD_CODE): $DASHBOARD_URL"
  fi
fi

echo
if [[ "$FAILED" -eq 0 ]]; then
  echo "Smoke test OK"
  exit 0
fi
echo "$FAILED verificacion(es) fallaron"
exit 1
