# Contratos API — fog y nube

Este documento congela el contrato entre el nodo fog y AWS. La app Android sigue usando `POST /api/reading` contra el fog en la primera fase.

## 1. Autenticación

```http
Authorization: Bearer <token>
Content-Type: application/json
```

- El token se valida dentro de la Lambda de ingesta/consulta.
- No se usan API keys de API Gateway: son exclusivas de REST API.
- El token se configura por variable de entorno y nunca se versiona.
- `401` si falta o es inválido; `403` si el token no tiene permiso para el recurso.

## 2. Ingesta de ventanas agregadas

```http
POST /api/v1/windows
```

```json
{
  "window_id": "w-device-001-2026-11-29T15:30:00Z",
  "device_id": "device-001",
  "session_id": "session-001",
  "window_start": "2026-11-29T15:30:00Z",
  "window_end": "2026-11-29T15:30:15Z",
  "model_version": "knn-v1",
  "fingerprint_version": "v1",
  "prediction": {
    "status": "estimated",
    "room": "Lab 3",
    "point": 4,
    "zone": "interior",
    "confidence": 0.72
  },
  "readings_agg": [
    {
      "bssid": "70:0b:01:ef:f6:26",
      "rssi_mean": -61.5,
      "rssi_std": 2.1,
      "samples": 5
    },
    {
      "bssid": "70:0b:01:ef:f6:27",
      "rssi_mean": -74.0,
      "rssi_std": 1.4,
      "samples": 4
    }
  ],
  "metrics": {
    "raw_bytes": 4096,
    "sent_bytes": 640,
    "readings_raw": 18,
    "readings_agg": 2
  }
}
```

### Reglas

- `window_id` es único y se reutiliza en reintentos.
- `prediction` la calcula el **fog**; la nube la valida y persiste, no la recalcula en la ruta de ingesta.
- `readings_agg` no puede estar vacío.
- `rssi_mean` y `rssi_std` en dBm; `samples` entero mayor que cero.
- `prediction.status` es `estimated` o `unknown`.
- Si `status` es `unknown`, `room`, `point` y `zone` pueden ser `null`.
- `metrics` es opcional pero recomendado para medir la reducción de tráfico.
- No se envían lecturas crudas a la nube.

### Respuesta `201 Created`

```json
{
  "window_id": "w-device-001-2026-11-29T15:30:00Z",
  "status": "stored",
  "duplicate": false,
  "fingerprint_version": "v1"
}
```

### Reintento idempotente `200 OK`

```json
{
  "window_id": "w-device-001-2026-11-29T15:30:00Z",
  "status": "stored",
  "duplicate": true,
  "fingerprint_version": "v1"
}
```

### Errores

| Código | Caso |
|---|---|
| `400` | JSON inválido o campos faltantes |
| `401` | Token ausente o inválido |
| `403` | Token sin permiso |
| `409` | Mismo `window_id` con contenido diferente |
| `422` | Sin APs suficientes o predicción desconocida |
| `503` | Modelo o dependencia no disponible |

## 3. Consulta para el dashboard

```http
GET /api/v1/devices
GET /api/v1/devices/{device_id}/latest
GET /api/v1/devices/{device_id}/history?limit=50
```

### `GET /api/v1/devices`

```json
{
  "devices": [
    {
      "device_id": "device-001",
      "last_seen_at": "2026-11-29T15:30:15Z",
      "status": "live"
    }
  ]
}
```

### `GET /api/v1/devices/{device_id}/latest`

```json
{
  "device_id": "device-001",
  "last_seen_at": "2026-11-29T15:30:15Z",
  "stale": false,
  "prediction": {
    "status": "estimated",
    "room": "Lab 3",
    "point": 4,
    "zone": "interior",
    "confidence": 0.72,
    "model_version": "knn-v1",
    "fingerprint_version": "v1"
  }
}
```

- `stale` es `true` si la última ventana supera el umbral acordado (propuesta: 35 s).
- Una ubicación antigua no se presenta como actual.

### `GET /api/v1/devices/{device_id}/history?limit=50`

```json
{
  "device_id": "device-001",
  "items": [
    {
      "window_id": "w-device-001-2026-11-29T15:30:00Z",
      "window_start": "2026-11-29T15:30:00Z",
      "room": "Lab 3",
      "point": 4,
      "zone": "interior",
      "confidence": 0.72,
      "model_version": "knn-v1",
      "fingerprint_version": "v1"
    }
  ]
}
```

## 4. Compatibilidad con Android

- `POST /api/reading` existe **solo en el fog**, con el payload actual:

```json
{
  "device_id": "paciente_01",
  "router_bssid": "aa:bb:cc:dd:ee:ff",
  "rssi": -62
}
```

- El fog agrupa estas lecturas en ventanas y recién entonces habla con la nube.
- La app no necesita cambios para la primera fase.

## 5. Fingerprints versionados

### Layout en S3

```text
fingerprints/
  latest.json
  v1/
    fingerprint.csv
  v2/
    fingerprint.csv
```

### `latest.json`

```json
{
  "version": "v2",
  "key": "fingerprints/v2/fingerprint.csv",
  "csv_url": "v2/fingerprint.csv",
  "model": "knn-v1",
  "published_at": "2026-11-30T03:00:00Z"
}
```

- `csv_url` es opcional. Si está presente, el fog lo resuelve relativo a `latest.json`; si no, deriva la URL desde `key`.
- `key` se mantiene para trazabilidad con el layout de S3.

### Flujo del fog

1. Consulta `fingerprints/latest.json`.
2. Si `version` difiere de la activa, descarga el CSV.
3. Valida columnas, BSSID y rangos RSSI.
4. Activa la versión de forma atómica y registra la anterior.
5. Las ventanas siguientes reportan la nueva `fingerprint_version`.

## 6. Privacidad

- Las lecturas crudas en vivo quedan en la LAN y no se envían a la nube; el SQLite del fog guarda ventanas agregadas e historial.
- La nube recibe únicamente resúmenes agregados por ventana y la predicción.
- El fingerprint es un dataset de entrenamiento versionado; no son lecturas en vivo.
- El token y las credenciales AWS no se guardan en el repositorio.

## 7. Estado de implementación

- `POST /api/v1/windows` implementado en `cloud/lambda/ingest` con token `API_TOKEN`, idempotencia y escritura condicional en DynamoDB.
- `GET /api/v1/devices`, `GET /api/v1/devices/{device_id}/latest` y `GET /api/v1/devices/{device_id}/history?limit=` implementados en `cloud/lambda/query`.
- La Lambda de ingesta aplica 422 si hay menos de 2 APs o si `prediction.status` es `unknown`.
- El token lo genera Terraform y se obtiene con `terraform output -raw api_token`.
- Prueba de integración reproducible: `./scripts/e2e_cloud.sh`.
- Pendiente: alertas SNS, reentrenamiento y publicación de `latest.json` para la sincronización del fog.
