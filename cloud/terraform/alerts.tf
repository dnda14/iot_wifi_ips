resource "aws_sns_topic" "alerts" {
  name = "${local.name_prefix}-alerts"

  tags = {
    Name = "${local.name_prefix}-alerts"
  }
}

resource "aws_sns_topic_subscription" "alerts_email" {
  count = var.alert_email != "" ? 1 : 0

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_dynamodb_table" "alert_state" {
  name         = "${local.name_prefix}-alert-state"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "alert_key"

  attribute {
    name = "alert_key"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }

  tags = {
    Name = "${local.name_prefix}-alert-state"
  }
}

data "archive_file" "alerts" {
  type        = "zip"
  output_path = "${path.module}/alerts.zip"

  source {
    content  = file("${path.module}/../lambda/alerts/__init__.py")
    filename = "alerts/__init__.py"
  }

  source {
    content  = file("${path.module}/../lambda/alerts/service.py")
    filename = "alerts/service.py"
  }

  source {
    content  = file("${path.module}/../lambda/alerts/store.py")
    filename = "alerts/store.py"
  }

  source {
    content  = file("${path.module}/../lambda/alerts/runtime.py")
    filename = "alerts/runtime.py"
  }

  source {
    content  = file("${path.module}/../lambda/alerts/handler.py")
    filename = "alerts/handler.py"
  }

  source {
    content  = file("${path.module}/../lambda/alerts/offline_handler.py")
    filename = "alerts/offline_handler.py"
  }
}

resource "aws_cloudwatch_log_group" "alerts" {
  name              = "/aws/lambda/${local.name_prefix}-alerts"
  retention_in_days = 7
}

resource "aws_cloudwatch_log_group" "offline" {
  name              = "/aws/lambda/${local.name_prefix}-offline"
  retention_in_days = 7
}

resource "aws_lambda_function" "alerts" {
  function_name    = "${local.name_prefix}-alerts"
  role             = local.lambda_role_arn
  runtime          = "python3.12"
  handler          = "alerts.handler.lambda_handler"
  filename         = data.archive_file.alerts.output_path
  source_code_hash = data.archive_file.alerts.output_base64sha256
  timeout          = 30
  memory_size      = 256

  environment {
    variables = {
      ALERTS_TOPIC_ARN           = aws_sns_topic.alerts.arn
      ALERT_STATE_TABLE          = aws_dynamodb_table.alert_state.name
      DEVICES_TABLE              = aws_dynamodb_table.devices_latest.name
      ALERT_CONFIDENCE_THRESHOLD = tostring(var.alert_confidence_threshold)
      ALERT_ALLOWED_ZONES        = join(",", var.alert_allowed_zones)
      ALERT_COOLDOWN_SECONDS     = tostring(var.alert_cooldown_seconds)
      OFFLINE_THRESHOLD_SECONDS  = tostring(var.offline_threshold_seconds)
    }
  }

  depends_on = [aws_cloudwatch_log_group.alerts]

  tags = {
    Name = "${local.name_prefix}-alerts"
  }
}

resource "aws_lambda_function" "offline" {
  function_name    = "${local.name_prefix}-offline"
  role             = local.lambda_role_arn
  runtime          = "python3.12"
  handler          = "alerts.offline_handler.lambda_handler"
  filename         = data.archive_file.alerts.output_path
  source_code_hash = data.archive_file.alerts.output_base64sha256
  timeout          = 30
  memory_size      = 256

  environment {
    variables = {
      ALERTS_TOPIC_ARN           = aws_sns_topic.alerts.arn
      ALERT_STATE_TABLE          = aws_dynamodb_table.alert_state.name
      DEVICES_TABLE              = aws_dynamodb_table.devices_latest.name
      ALERT_CONFIDENCE_THRESHOLD = tostring(var.alert_confidence_threshold)
      ALERT_ALLOWED_ZONES        = join(",", var.alert_allowed_zones)
      ALERT_COOLDOWN_SECONDS     = tostring(var.alert_cooldown_seconds)
      OFFLINE_THRESHOLD_SECONDS  = tostring(var.offline_threshold_seconds)
    }
  }

  depends_on = [aws_cloudwatch_log_group.offline]

  tags = {
    Name = "${local.name_prefix}-offline"
  }
}

resource "aws_lambda_event_source_mapping" "alerts" {
  event_source_arn                   = aws_dynamodb_table.windows.stream_arn
  function_name                      = aws_lambda_function.alerts.arn
  starting_position                  = "LATEST"
  batch_size                         = 10
  maximum_batching_window_in_seconds = 1
  function_response_types            = ["ReportBatchItemFailures"]
  bisect_batch_on_function_error     = true

  depends_on = [aws_lambda_function.alerts]
}

resource "aws_cloudwatch_event_rule" "offline" {
  name                = "${local.name_prefix}-offline"
  schedule_expression = var.offline_schedule

  tags = {
    Name = "${local.name_prefix}-offline"
  }
}

resource "aws_lambda_permission" "offline_events" {
  statement_id  = "AllowEventBridgeInvokeOffline"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.offline.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.offline.arn
}

resource "aws_cloudwatch_event_target" "offline" {
  rule      = aws_cloudwatch_event_rule.offline.name
  target_id = "offline-lambda"
  arn       = aws_lambda_function.offline.arn

  depends_on = [aws_lambda_permission.offline_events]
}
