# Límites y hallazgos de Vocareum

Verificación realizada el 2026-11-29 sobre AWS Academy Learner Lab.

- Cuenta: `828868888093`
- Región: `us-east-1`
- Rol de ejecución Lambda: `arn:aws:iam::828868888093:role/LabRole`
- Perfil AWS CLI: `vocareum`

## Verificado y funcionando

| Servicio | Prueba | Resultado |
|---|---|---|
| STS | `get-caller-identity` | OK |
| Lambda | crear e invocar `health` | OK |
| API Gateway | HTTP API + `GET /health` | 200 |
| DynamoDB | crear tablas, CRUD, TTL, streams | OK |
| S3 | crear bucket, versionado, objetos | OK |
| S3 | website + política pública | OK |
| S3 | dashboard público | 200 |
| SNS | crear y eliminar topic | OK |
| EventBridge | crear y eliminar regla | OK |
| CloudWatch | log group de Lambda | OK |

## Restricción encontrada

El SCP del laboratorio niega `s3:GetBucketObjectLockConfiguration`:

```text
AccessDenied: ... not authorized to perform:
s3:GetBucketObjectLockConfiguration ... with an explicit deny
in a service control policy
```

El provider `hashicorp/aws` 5.x lee esa configuración al refrescar `aws_s3_bucket`, por lo que `terraform apply` falla después de crear el bucket.

### Solución aplicada

- Los buckets se crean con un bootstrap idempotente (`terraform_data.buckets` + AWS CLI `head-bucket`/`create-bucket`).
- Terraform gestiona versionado, website, política pública y objetos con recursos que no leen object lock.
- No se declaran recursos `aws_s3_bucket` en este laboratorio.
- Fuera de Vocareum se puede volver al recurso normal `aws_s3_bucket`.

## Pendiente de verificar en fases siguientes

- DynamoDB Streams → Lambda (stream habilitado, consumidor aún no creado).
- SNS con suscripción por email (requiere confirmar el correo).
- CloudFront, SQS, IoT Core, SES/SMS (opcionales).
- Token/authorizer en API Gateway (Fase 2).

## Operación

- Las credenciales expiran al terminar la sesión del laboratorio; renovar el perfil `vocareum`.
- El estado de Terraform es local y está ignorado por Git.
- El bootstrap usa AWS CLI en la máquina que ejecuta Terraform; el perfil se toma de `aws_profile`.
- `terraform destroy` intenta vaciar y borrar los buckets, pero las versiones antiguas pueden requerir limpieza manual.
