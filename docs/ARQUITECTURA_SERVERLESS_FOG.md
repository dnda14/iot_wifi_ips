# Arquitectura serverless + fog — IPS Wi-Fi

Estado: Fases 0–4 completas: stack mínimo, módulo compartido, nodo fog e ingesta/consulta serverless. Faltan alertas y reentrenamiento. Rama `feature/serverless-fog`.

## 1. Objetivo

Convertir el prototipo de posicionamiento Wi-Fi en un sistema con tres capas:

- **Edge:** la app Android captura RSSI.
- **Fog:** un nodo local en la LAN agrupa, filtra y predice cerca del usuario, con autonomía si falla internet.
- **Cloud serverless:** AWS recibe resúmenes agregados, persiste, alerta, reentrena y publica nuevas versiones del fingerprint.

La app Android no se modifica en la primera fase: el nodo fog mantiene `POST /api/reading`.

## 2. Vista general

```text
┌────────────────────── LAN ──────────────────────┐        ┌──────────── AWS ────────────┐
│                                                 │        │                             │
│  Android (edge)                                 │        │  API Gateway HTTP API       │
│  captura RSSI ──POST /api/reading──► Fog node   │        │    ├─► Lambda ingest        │
│                                       │         │        │    ├─► Lambda query         │
│                                       ├─ ventana 15 s     │    └─► Lambda retrain       │
│                                       ├─ k-NN local      │                             │
│                                       ├─ SQLite          │  DynamoDB                   │
│                                       ├─ dashboard local │    ├─ windows                │
│                                       └─ outbox ──HTTPS──┼──► └─ devices_latest         │
│                                                 │        │                             │
│  Las lecturas crudas en vivo                    │        │  S3                         │
│  no salen de la LAN.                            │        │    ├─ fingerprints/vN.csv   │
│                                                 │        │    ├─ fingerprints/latest   │
│                                                 │        │    └─ dashboard estático    │
│                                                 │        │                             │
│                                                 │        │  DynamoDB Streams ─► Lambda │
│                                                 │        │        └─► SNS (alertas)    │
│                                                 │        │                             │
│                                                 │        │  EventBridge (nocturno)     │
│                                                 │        │        └─► Lambda retrain   │
│                                                 │        │                             │
│                                                 │        │  CloudWatch (logs/métricas) │
└─────────────────────────────────────────────────┘        └─────────────────────────────┘
```

## 3. Decisiones de diseño

### 3.1 Autenticación

- Se usa **HTTP API** con un token validado dentro de la Lambda (`Authorization: Bearer ...` o `x-api-token`).
- **No se usan API keys**: las API keys y los usage plans son exclusivos de **REST API**.
- Si más adelante se necesitan límites de tasa administrados por API Gateway para la prueba de carga, se migra a REST API con usage plan. Para el MVP, el control de tasa se mide y se aplica en el cliente/fog.

### 3.2 Conectividad del fog

- La máquina que ejecuta el servidor/fog **sí tiene salida a internet**.
- El fog sincroniza por esa conexión. La demo offline no depende de ella: el fog sigue localizando y encola; al volver la conexión, sincroniza.
- El informe debe explicar este enlace (cable, Wi-Fi del hogar o hotspot) y que el nodo fog puede operar sin él.

### 3.3 Privacidad

- Las **lecturas crudas en vivo** (RSSI por BSSID) permanecen en la LAN y no se envían a la nube; el fog las agrega en memoria.
- El SQLite del fog guarda **ventanas agregadas**, predicciones e historial; la outbox guarda los envíos pendientes.
- Hacia la nube viajan **resúmenes agregados por ventana** (media, desviación y número de muestras por BSSID) y la predicción.
- El `fingerprint.csv` sí se sube a S3, pero como **dataset de entrenamiento versionado**, no como lecturas en vivo.
- El dashboard local puede mostrar detalle; el dashboard cloud muestra el resumen y la predicción.

### 3.4 Event-driven

- **Alertas:** DynamoDB Streams sobre `windows` → Lambda de alertas → SNS (email). Reglas iniciales: zona no autorizada, confianza baja y dispositivo sin señal.
- **Reentrenamiento:** EventBridge (cron nocturno) → Lambda de reentrenamiento → S3 (`fingerprints/vN/fingerprint.csv` + `latest.json`) → SNS opcional.
- **Opcional:** SQS como buffer entre fog y Lambda si se quiere desacoplar la ingesta; CloudWatch para logs, métricas y alarmas.

### 3.5 Flujo bidireccional

- La nube recalcula el fingerprint con datos etiquetados de entrenamiento y publica una nueva versión.
- El fog consulta `fingerprints/latest.json`, descarga la versión nueva, la valida y la activa de forma atómica.
- Cada ventana enviada incluye `fingerprint_version` y `model_version` para trazabilidad.

### 3.6 Contrato agregado

- El fog no reenvía lecturas crudas: envía `readings_agg` con `bssid`, `rssi_mean`, `rssi_std` y `samples`.
- La idempotencia se garantiza con `window_id` y una escritura condicional en DynamoDB.
- La reducción de tráfico se mide comparando bytes crudos capturados contra bytes agregados enviados.

Ver `docs/CONTRATOS_API.md`.

### 3.7 Dónde se ejecuta la inferencia

- La predicción en tiempo real ocurre **solo en el fog**. Android recibe la ubicación del fog y el dashboard local la muestra sin depender de internet.
- La Lambda de ingesta **no recalcula** la ubicación: valida, aplica idempotencia y persiste la ventana agregada junto con la predicción calculada en el fog.
- El módulo compartido de k-NN se usa en dos lugares: inferencia local en el fog y evaluación/reentrenamiento batch en la nube (EventBridge → Lambda).
- La nube puede ofrecer un endpoint de predicción solo como depuración o respaldo opcional; no es la ruta principal.
- Así el procesamiento sensible a latencia queda cerca del usuario y la nube se encarga de almacenamiento, alertas y tareas programadas.

## 4. Componentes

### Edge

- `scanwifi` (Android) sin cambios en Fase 1.
- En Fase 2 opcional: `scan_id`, reintentos con el mismo identificador y URL configurable hacia fog o nube.

### Fog

- `fog/gateway.py`: recibe `POST /api/reading`, mantiene una ventana móvil de 15 s, exige mínimo de APs conocidos, predice con el módulo compartido, guarda ventanas agregadas en SQLite, encola en la outbox y sirve el dashboard local.
- `fog/outbox.py`: cola SQLite persistente con reintentos y backoff exponencial; sobrevive reinicios y modo offline.
- `fog/model_sync.py`: consulta `latest.json`, descarga el CSV, lo valida y lo activa de forma atómica con caché local.
- Dashboard local: se reutiliza el HTML actual de `servidor_ips.py` con una API compatible (`/api/estado`, `/api/ubicacion`, `/api/historial`), separado del dashboard cloud.

### Cloud

- **API Gateway HTTP API:** rutas `POST /api/v1/windows`, `GET /api/v1/devices`, `GET /api/v1/devices/{device_id}/latest`, `GET /api/v1/devices/{device_id}/history` y `GET /health`.
- **Lambda ingest:** valida token y esquema, exige al menos 2 APs y `prediction.status=estimated` (422), aplica idempotencia con escritura condicional en DynamoDB, guarda la ventana y actualiza `devices_latest`; no recalcula la ubicación.
- **Lambda query:** lista dispositivos, última ubicación e historial; si falta `devices_latest`, cae a `windows`.
- **Token:** generado por Terraform (`random_password`), inyectado como `API_TOKEN` en ingest/query; se obtiene con `terraform output -raw api_token`.
- **Lambda retrain:** reconstruye fingerprints desde datos etiquetados en S3, evalúa con el módulo compartido y publica versión.
- **Lambda alerts:** consume DynamoDB Streams y publica en SNS según reglas.
- **DynamoDB:** `windows` (agregados, TTL, stream) y `devices_latest`.
- **S3:** fingerprints versionados, `latest.json` y dashboard estático.
- **CloudWatch:** logs y métricas.
- **SNS:** alertas por email.
- **EventBridge:** reentrenamiento programado.

## 5. Flujos

### 5.1 Ingesta

```text
Android → fog (/api/reading)
        → ventana agregada + predicción local
        → SQLite (historial + outbox)
        → HTTPS API Gateway → Lambda ingest
        → DynamoDB windows + devices_latest
        → dashboard cloud
```

### 5.2 Offline y reconexión

```text
sin internet → fog sigue prediciendo y guardando
             → outbox acumula ventanas
vuelve internet → sync con reintentos/backoff
                → idempotencia por window_id evita duplicados
```

### 5.3 Reentrenamiento y actualización

```text
EventBridge (nocturno) → Lambda retrain
  → lee dataset etiquetado en S3
  → construye fingerprint y evalúa
  → publica fingerprints/vN + latest.json
fog → consulta latest.json → descarga vN → valida → activa
```

### 5.4 Alertas

```text
DynamoDB Streams (windows) → Lambda alerts
  → evalúa reglas → SNS → email
```

## 6. Restricciones de Vocareum

- Región permitida: `us-east-1` o `us-west-2`; el proyecto usa `us-east-1`.
- **LabRole** es el rol preexistente para Lambda; no se crean roles IAM.
- Credenciales temporales por sesión; hay que renovarlas y no commitearlas.
- Lista de servicios variable según el laboratorio; verificar IoT Core, SNS, EventBridge y S3 público en el smoke test.
- Presupuesto limitado: DynamoDB on-demand, Lambda de poca memoria, sin NAT Gateway ni EC2.
- Si el bucket público está bloqueado, plan B para el dashboard: CloudFront con OAI o HTML servido por Lambda/API Gateway.
- El SCP del laboratorio niega `s3:GetBucketObjectLockConfiguration`; por eso los buckets se aprovisionan con `terraform_data.buckets` y AWS CLI, y no con `aws_s3_bucket`. Ver `docs/LIMITES_VOCAREUM.md`.

## 7. Terraform

```text
cloud/terraform/
  versions.tf          proveedores y versión de Terraform
  providers.tf         región, perfil y tags comunes
  variables.tf         configuración
  locals.tf            nombres, ARN de LabRole y tags
  dynamodb.tf          windows + devices_latest
  bootstrap.tf         creacion idempotente de buckets via AWS CLI
  s3.tf                versionado, fingerprints, dashboard y politica
  lambda.tf            Lambdas health/ingest/query, log groups y empaquetado
  api.tf               HTTP API, integraciones y rutas
  secrets.tf           token aleatorio compartido por ingest/query
  outputs.tf           URLs, tablas, buckets, token y funciones
```

- Estado local (no se sube al repo).
- `LabRole` se referencia por ARN construido con el account ID, sin `iam:GetRole`.
- Empaquetado de Lambda con `archive_file`.
- `bootstrap.tf` evita el recurso `aws_s3_bucket` por la restricción del SCP de Vocareum.

### 7.1 Código compartido (`shared/ips_core`)

```text
shared/
  ips_core/
    models.py         KnnConfig, FingerprintReference, Fingerprint, Prediction
    fingerprint.py    carga y validacion estricta de fingerprint.csv
    preprocess.py     agregacion RSSI (media, desviacion, muestras) y BSSID
    knn.py            k-NN ponderado con paridad exacta con servidor_ips.py
    validation.py     token Bearer/x-api-token y esquema de ventana
    idempotency.py    JSON canonico, SHA-256 y decision create/duplicate/conflict
    api.py            manejo puro de POST /api/v1/windows (201/200/409/401/400)
  tests/
```

- La capa es pura: no importa AWS ni frameworks; los adaptadores DynamoDB y handlers Lambda viven en `cloud/lambda/`.
- Pruebas: `python3 -m unittest discover -s shared/tests -t . -v` (88 pruebas).
- `test_parity.py` importa `servidor_ips.py` en un directorio temporal y compara los 293 escaneos de `escaneos.csv`; todos coinciden en sala, punto, zona, confianza, APs y vecinos.

### 7.2 Nodo fog (`fog`)

```text
fog/
  gateway.py       HTTP /api/reading, ventanas, predicción local, SQLite y dashboard
  outbox.py        cola persistente con backoff
  model_sync.py    sincronización y activación atómica del fingerprint
  tests/
```

- Pruebas del fog: `python3 -m unittest discover -s fog/tests -t . -v` (34 pruebas).
- Suite completa: `python3 -m unittest discover -s . -t .` (163 pruebas: 88 shared + 34 fog + 41 cloud).
- Ejecución local:

```bash
python3 -m fog.gateway --host 0.0.0.0 --port 8000
```

- Envío a la nube con el token generado por Terraform:

```bash
TOKEN="$(terraform -chdir=cloud/terraform output -raw api_token)"
INGEST="$(terraform -chdir=cloud/terraform output -raw ingest_url)"
python3 -m fog.gateway --host 0.0.0.0 --port 8000 \
  --cloud-url "$INGEST" --cloud-token "$TOKEN"
```

- La sincronización de fingerprints (`--sync-url`) queda pendiente de exponer `latest.json` desde el bucket de artefactos.

### 7.3 Lambdas cloud (`cloud/lambda`)

```text
cloud/
  lambda/
    ingest/  service.py (contrato + 422 + idempotencia), store.py (DynamoDB), handler.py
    query/   service.py (rutas), store.py (DynamoDB), handler.py
    health/  handler.py
  tests/     41 pruebas de ingesta, store y consulta
```

- Endpoints desplegados: `POST /api/v1/windows`, `GET /api/v1/devices`, `GET /api/v1/devices/{device_id}/latest`, `GET /api/v1/devices/{device_id}/history?limit=`.
- `POST /api/v1/windows` devuelve 201/200/409/401/400/422; el 422 cubre menos de 2 APs y predicciones `unknown`.
- Prueba de integración reproducible: `./scripts/e2e_cloud.sh` (crea una ventana, verifica duplicado/conflicto/422/401, consulta y limpia DynamoDB).

## 8. Métricas para el informe

- Latencia de predicción local vs latencia extremo a extremo a la nube.
- Bytes crudos capturados vs bytes agregados enviados (reducción real).
- Ventanas sincronizadas, duplicados rechazados y reintentos.
- Tiempo de operación offline y recuperación.
- Invocaciones Lambda, escrituras DynamoDB y costo estimado dentro del crédito del lab.
- Tasa de acierto del modelo con evaluación sin fuga de datos.

## 9. Demo propuesta

1. Android envía lecturas al fog; el dashboard local muestra la ubicación.
2. Se corta internet; el fog sigue localizando y acumulando en outbox.
3. Se restaura internet; el fog sincroniza y el dashboard cloud muestra el historial.
4. Se dispara una alerta (zona no autorizada) y llega el correo SNS.
5. Se publica `fingerprint v2`; el fog la descarga y la reporta como versión activa.

## 10. Estado de avance

- [x] Rama `feature/serverless-fog`.
- [x] Documento de arquitectura y contratos.
- [x] Esqueleto Terraform del stack mínimo.
- [x] Credenciales de Vocareum configuradas.
- [x] `terraform apply` del stack mínimo.
- [x] Smoke test de servicios y dashboard público.
- [x] Módulo k-NN compartido.
- [x] Validador de contrato, idempotencia y capa API pura.
- [x] Fog gateway y outbox.
- [x] Sincronización de fingerprints en el fog.
- [x] Lambdas de ingesta y consulta.
- [x] Prueba de integración manual fog → ingesta → DynamoDB → consulta.
- [ ] Alertas SNS y reentrenamiento.
- [ ] Pruebas de carga y demo final.
