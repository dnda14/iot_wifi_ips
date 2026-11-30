resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = local.artifacts_bucket_name

  versioning_configuration {
    status = "Enabled"
  }

  depends_on = [terraform_data.buckets]
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket = local.artifacts_bucket_name

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true

  depends_on = [terraform_data.buckets]
}

resource "aws_s3_object" "fingerprint_v1" {
  bucket       = local.artifacts_bucket_name
  key          = "fingerprints/${var.fingerprint_version}/fingerprint.csv"
  source       = "${path.module}/../../procesamiento/datos_entrada/fingerprint.csv"
  etag         = filemd5("${path.module}/../../procesamiento/datos_entrada/fingerprint.csv")
  content_type = "text/csv"

  depends_on = [terraform_data.buckets]
}

resource "aws_s3_object" "fingerprint_latest" {
  bucket       = local.artifacts_bucket_name
  key          = "fingerprints/latest.json"
  content_type = "application/json"

  content = jsonencode({
    version = var.fingerprint_version
    key     = aws_s3_object.fingerprint_v1.key
    model   = "knn-v1"
  })

  depends_on = [terraform_data.buckets]
}

resource "aws_s3_bucket_public_access_block" "dashboard" {
  count = var.enable_public_dashboard ? 1 : 0

  bucket = local.dashboard_bucket_name

  block_public_acls       = false
  block_public_policy     = false
  ignore_public_acls      = false
  restrict_public_buckets = false

  depends_on = [terraform_data.buckets]
}

resource "aws_s3_bucket_website_configuration" "dashboard" {
  count = var.enable_public_dashboard ? 1 : 0

  bucket = local.dashboard_bucket_name

  index_document {
    suffix = "index.html"
  }

  depends_on = [terraform_data.buckets]
}

data "aws_iam_policy_document" "dashboard_public_read" {
  count = var.enable_public_dashboard ? 1 : 0

  statement {
    sid    = "PublicReadGetObject"
    effect = "Allow"

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    actions   = ["s3:GetObject"]
    resources = ["arn:aws:s3:::${local.dashboard_bucket_name}/*"]
  }
}

resource "aws_s3_bucket_policy" "dashboard_public_read" {
  count = var.enable_public_dashboard ? 1 : 0

  bucket     = local.dashboard_bucket_name
  policy     = data.aws_iam_policy_document.dashboard_public_read[0].json
  depends_on = [aws_s3_bucket_public_access_block.dashboard, terraform_data.buckets]
}

resource "aws_s3_object" "dashboard_index" {
  bucket       = local.dashboard_bucket_name
  key          = "index.html"
  source       = "${path.module}/../dashboard/index.html"
  etag         = filemd5("${path.module}/../dashboard/index.html")
  content_type = "text/html; charset=utf-8"

  depends_on = [terraform_data.buckets]
}
