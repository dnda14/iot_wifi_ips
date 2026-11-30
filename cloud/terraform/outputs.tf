output "aws_profile" {
  description = "Perfil de AWS CLI usado por Terraform."
  value       = var.aws_profile
}

output "api_base_url" {
  description = "URL base del HTTP API desplegado."
  value       = trimsuffix(aws_apigatewayv2_stage.default.invoke_url, "/")
}

output "health_url" {
  description = "Endpoint de verificacion del stack minimo."
  value       = "${trimsuffix(aws_apigatewayv2_stage.default.invoke_url, "/")}/health"
}

output "health_function_name" {
  description = "Nombre de la funcion Lambda de salud."
  value       = aws_lambda_function.health.function_name
}

output "windows_table" {
  description = "Tabla DynamoDB de ventanas agregadas."
  value       = aws_dynamodb_table.windows.name
}

output "devices_table" {
  description = "Tabla DynamoDB con la ultima ubicacion por dispositivo."
  value       = aws_dynamodb_table.devices_latest.name
}

output "artifacts_bucket" {
  description = "Bucket privado de fingerprints y artefactos."
  value       = local.artifacts_bucket_name
}

output "dashboard_bucket" {
  description = "Bucket del dashboard estatico."
  value       = local.dashboard_bucket_name
}

output "dashboard_url" {
  description = "URL publica del dashboard o deshabilitado si el lab bloquea el acceso publico."
  value       = var.enable_public_dashboard ? "http://${one(aws_s3_bucket_website_configuration.dashboard[*].website_endpoint)}" : "deshabilitado"
}

output "lambda_role_arn" {
  description = "Rol usado por las funciones Lambda."
  value       = local.lambda_role_arn
}

output "api_token" {
  description = "Token Bearer compartido por fog, ingesta y consulta."
  value       = random_password.api_token.result
  sensitive   = true
}

output "ingest_url" {
  description = "Endpoint para publicar ventanas agregadas."
  value       = "${trimsuffix(aws_apigatewayv2_stage.default.invoke_url, "/")}/api/v1/windows"
}

output "devices_url" {
  description = "Endpoint base para consultar dispositivos."
  value       = "${trimsuffix(aws_apigatewayv2_stage.default.invoke_url, "/")}/api/v1/devices"
}

output "ingest_function_name" {
  description = "Nombre de la Lambda de ingesta."
  value       = aws_lambda_function.ingest.function_name
}

output "query_function_name" {
  description = "Nombre de la Lambda de consulta."
  value       = aws_lambda_function.query.function_name
}

output "alerts_topic_arn" {
  description = "ARN del topic SNS de alertas."
  value       = aws_sns_topic.alerts.arn
}

output "alert_state_table" {
  description = "Tabla DynamoDB de cooldown y deduplicacion de alertas."
  value       = aws_dynamodb_table.alert_state.name
}

output "alerts_function_name" {
  description = "Nombre de la Lambda que procesa el stream de ventanas."
  value       = aws_lambda_function.alerts.function_name
}

output "offline_function_name" {
  description = "Nombre de la Lambda programada para dispositivos offline."
  value       = aws_lambda_function.offline.function_name
}
