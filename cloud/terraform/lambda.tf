data "archive_file" "health" {
  type        = "zip"
  source_dir  = "${path.module}/../lambda/health"
  output_path = "${path.module}/health.zip"
}

resource "aws_cloudwatch_log_group" "health" {
  name              = "/aws/lambda/${local.name_prefix}-health"
  retention_in_days = 7
}

resource "aws_lambda_function" "health" {
  function_name    = "${local.name_prefix}-health"
  role             = local.lambda_role_arn
  runtime          = "python3.12"
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.health.output_path
  source_code_hash = data.archive_file.health.output_base64sha256
  timeout          = 10
  memory_size      = 128

  environment {
    variables = {
      PROJECT_NAME        = var.project_name
      ENVIRONMENT         = var.environment
      WINDOWS_TABLE       = aws_dynamodb_table.windows.name
      DEVICES_TABLE       = aws_dynamodb_table.devices_latest.name
      FINGERPRINTS_BUCKET = local.artifacts_bucket_name
    }
  }

  depends_on = [aws_cloudwatch_log_group.health]

  tags = {
    Name = "${local.name_prefix}-health"
  }
}

data "archive_file" "ingest" {
  type        = "zip"
  output_path = "${path.module}/ingest.zip"

  dynamic "source" {
    for_each = local.lambda_shared_files
    content {
      content  = file("${path.module}/../../${source.value}")
      filename = source.value
    }
  }

  source {
    content  = file("${path.module}/../lambda/ingest/__init__.py")
    filename = "ingest/__init__.py"
  }

  source {
    content  = file("${path.module}/../lambda/ingest/handler.py")
    filename = "ingest/handler.py"
  }

  source {
    content  = file("${path.module}/../lambda/ingest/service.py")
    filename = "ingest/service.py"
  }

  source {
    content  = file("${path.module}/../lambda/ingest/store.py")
    filename = "ingest/store.py"
  }
}

resource "aws_cloudwatch_log_group" "ingest" {
  name              = "/aws/lambda/${local.name_prefix}-ingest"
  retention_in_days = 7
}

resource "aws_lambda_function" "ingest" {
  function_name    = "${local.name_prefix}-ingest"
  role             = local.lambda_role_arn
  runtime          = "python3.12"
  handler          = "ingest.handler.lambda_handler"
  filename         = data.archive_file.ingest.output_path
  source_code_hash = data.archive_file.ingest.output_base64sha256
  timeout          = 10
  memory_size      = 256

  environment {
    variables = {
      PROJECT_NAME    = var.project_name
      ENVIRONMENT     = var.environment
      WINDOWS_TABLE   = aws_dynamodb_table.windows.name
      DEVICES_TABLE   = aws_dynamodb_table.devices_latest.name
      API_TOKEN       = random_password.api_token.result
      WINDOW_TTL_DAYS = "90"
    }
  }

  depends_on = [aws_cloudwatch_log_group.ingest]

  tags = {
    Name = "${local.name_prefix}-ingest"
  }
}

data "archive_file" "query" {
  type        = "zip"
  output_path = "${path.module}/query.zip"

  dynamic "source" {
    for_each = local.lambda_shared_files
    content {
      content  = file("${path.module}/../../${source.value}")
      filename = source.value
    }
  }

  source {
    content  = file("${path.module}/../lambda/query/__init__.py")
    filename = "query/__init__.py"
  }

  source {
    content  = file("${path.module}/../lambda/query/handler.py")
    filename = "query/handler.py"
  }

  source {
    content  = file("${path.module}/../lambda/query/service.py")
    filename = "query/service.py"
  }

  source {
    content  = file("${path.module}/../lambda/query/store.py")
    filename = "query/store.py"
  }
}

resource "aws_cloudwatch_log_group" "query" {
  name              = "/aws/lambda/${local.name_prefix}-query"
  retention_in_days = 7
}

resource "aws_lambda_function" "query" {
  function_name    = "${local.name_prefix}-query"
  role             = local.lambda_role_arn
  runtime          = "python3.12"
  handler          = "query.handler.lambda_handler"
  filename         = data.archive_file.query.output_path
  source_code_hash = data.archive_file.query.output_base64sha256
  timeout          = 10
  memory_size      = 256

  environment {
    variables = {
      PROJECT_NAME  = var.project_name
      ENVIRONMENT   = var.environment
      WINDOWS_TABLE = aws_dynamodb_table.windows.name
      DEVICES_TABLE = aws_dynamodb_table.devices_latest.name
      API_TOKEN     = random_password.api_token.result
    }
  }

  depends_on = [aws_cloudwatch_log_group.query]

  tags = {
    Name = "${local.name_prefix}-query"
  }
}
