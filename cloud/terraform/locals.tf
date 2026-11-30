data "aws_caller_identity" "current" {}

locals {
  account_id      = data.aws_caller_identity.current.account_id
  name_prefix     = "${var.project_name}-${var.environment}"
  lambda_role_arn = "arn:aws:iam::${local.account_id}:role/${var.lab_role_name}"

  common_tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
    Course      = "serverless-fog"
  }

  artifacts_bucket_name = "${local.name_prefix}-artifacts-${local.account_id}"
  dashboard_bucket_name = "${local.name_prefix}-dashboard-${local.account_id}"

  lambda_shared_files = [
    "shared/__init__.py",
    "shared/ips_core/__init__.py",
    "shared/ips_core/api.py",
    "shared/ips_core/fingerprint.py",
    "shared/ips_core/idempotency.py",
    "shared/ips_core/knn.py",
    "shared/ips_core/models.py",
    "shared/ips_core/preprocess.py",
    "shared/ips_core/validation.py",
  ]
}
