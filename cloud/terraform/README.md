# Stack mínimo AWS — Terraform

Fases 1–4: S3 + DynamoDB + Lambdas (health/ingest/query) + HTTP API con `LabRole`.

## Requisitos

- Terraform >= 1.6
- AWS CLI v2
- Credenciales temporales de Vocareum (AWS Academy Learner Lab)

## 1. Credenciales

En Vocareum: **AWS Details → AWS CLI**. Copia los valores de la sesión.

Opción A, perfil de AWS CLI:

```bash
aws configure set aws_access_key_id "<ACCESS_KEY_ID>" --profile vocareum
aws configure set aws_secret_access_key "<SECRET_ACCESS_KEY>" --profile vocareum
aws configure set aws_session_token "<SESSION_TOKEN>" --profile vocareum
aws configure set region us-east-1 --profile vocareum
aws sts get-caller-identity --profile vocareum
```

Opción B, variables de entorno:

```bash
export AWS_ACCESS_KEY_ID="<ACCESS_KEY_ID>"
export AWS_SECRET_ACCESS_KEY="<SECRET_ACCESS_KEY>"
export AWS_SESSION_TOKEN="<SESSION_TOKEN>"
export AWS_DEFAULT_REGION="us-east-1"
aws sts get-caller-identity
```

Las credenciales expiran al terminar la sesión del laboratorio. No las subas al repositorio.

## 2. Configuración

Ya existe un `terraform.tfvars` local (ignorado por Git) con `aws_profile = "vocareum"`.
Ajusta `aws_profile = null` si usas variables de entorno. La plantilla está en `terraform.tfvars.example`.

## 3. Despliegue

```bash
terraform init
terraform fmt -recursive
terraform validate
terraform plan -out=tfplan
terraform apply tfplan
```

## 4. Verificación

```bash
terraform output health_url
curl "$(terraform output -raw health_url)"
terraform output -raw api_token >/dev/null   # token sensible; no lo imprimas
../../scripts/smoke_test.sh
../../scripts/e2e_cloud.sh
```

`e2e_cloud.sh` publica una ventana de prueba, verifica 201/200/409/422/401, consulta dispositivos/última ubicación/historial y limpia los datos de DynamoDB. Toma el perfil desde la salida `aws_profile` de Terraform.

El smoke test comprueba:

- credenciales y `/health`
- invocación directa de Lambda
- CRUD en DynamoDB y streams
- CRUD en S3
- creación/eliminación de topic SNS
- creación/eliminación de regla EventBridge
- acceso público al dashboard

## 5. Dashboard público

`enable_public_dashboard = true` publica el bucket como sitio estático. En este laboratorio se verificó que el acceso público funciona.

- Si otro laboratorio lo bloquea, el `apply` falla en la política del bucket. Cambia a `false` y vuelve a aplicar.
- Plan B: CloudFront con OAI o servir el HTML desde Lambda/API Gateway.

## 6. Nota sobre buckets y SCP

Vocareum niega `s3:GetBucketObjectLockConfiguration`, operación que el provider AWS 5.x consulta al leer `aws_s3_bucket`. Por eso:

- `bootstrap.tf` crea los buckets con AWS CLI de forma idempotente (`terraform_data.buckets`).
- El resto de la configuración S3 (versionado, website, política y objetos) sí la gestiona Terraform.
- No agregues recursos `aws_s3_bucket` mientras uses este laboratorio.
- El bootstrap requiere AWS CLI y el perfil indicado en `aws_profile`.

Detalle completo en `docs/LIMITES_VOCAREUM.md`.

## 7. Destruir

```bash
terraform destroy
```

El estado es local (`terraform.tfstate`), ignorado por Git. No hay backend remoto todavía.

## 8. Alcance actual

Incluido y verificado:

- bucket privado de artefactos con `fingerprints/v1/fingerprint.csv` y `latest.json`
- bucket de dashboard con `index.html` y acceso público
- tablas `windows` (con stream y TTL) y `devices_latest`
- Lambdas `health`, `ingest` y `query` con sus log groups
- token `API_TOKEN` generado por Terraform e inyectado en ingest/query
- HTTP API con `GET /health`, `POST /api/v1/windows`, `GET /api/v1/devices`, `GET /api/v1/devices/{device_id}/latest` y `GET /api/v1/devices/{device_id}/history`
- reglas de ingesta: 2 APs mínimo, solo `prediction.status=estimated`, idempotencia y actualización de `devices_latest`
- integración manual y script `scripts/e2e_cloud.sh` (201/200/409/422/401 + consultas)
- SNS y EventBridge comprobados por el smoke test (aún sin recursos desplegados)

Pendiente para fases siguientes:

- Lambdas de alertas y reentrenamiento
- SNS, EventBridge, SQS opcional
- publicación de `latest.json` para la sincronización del fog
- dashboard conectado al API
