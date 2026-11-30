resource "aws_dynamodb_table" "windows" {
  name         = "${local.name_prefix}-windows"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "window_id"

  attribute {
    name = "window_id"
    type = "S"
  }

  attribute {
    name = "device_id"
    type = "S"
  }

  attribute {
    name = "window_start"
    type = "S"
  }

  global_secondary_index {
    name            = "device_id-window_start"
    hash_key        = "device_id"
    range_key       = "window_start"
    projection_type = "ALL"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }

  stream_enabled   = true
  stream_view_type = "NEW_IMAGE"

  tags = {
    Name = "${local.name_prefix}-windows"
  }
}

resource "aws_dynamodb_table" "devices_latest" {
  name         = "${local.name_prefix}-devices-latest"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "device_id"

  attribute {
    name = "device_id"
    type = "S"
  }

  tags = {
    Name = "${local.name_prefix}-devices-latest"
  }
}
