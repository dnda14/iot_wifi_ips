locals {
  aws_cli_profile_arg = var.aws_profile != null ? "--profile ${var.aws_profile}" : ""
}

resource "terraform_data" "buckets" {
  triggers_replace = [
    local.artifacts_bucket_name,
    local.dashboard_bucket_name,
    local.aws_cli_profile_arg,
  ]

  provisioner "local-exec" {
    interpreter = ["/bin/bash", "-c"]
    command     = <<-EOT
      set -euo pipefail
      for bucket in "${local.artifacts_bucket_name}" "${local.dashboard_bucket_name}"; do
        if ! aws s3api head-bucket --bucket "$bucket" ${local.aws_cli_profile_arg} 2>/dev/null; then
          aws s3api create-bucket --bucket "$bucket" ${local.aws_cli_profile_arg} >/dev/null
        fi
      done
    EOT
  }

  provisioner "local-exec" {
    when        = destroy
    interpreter = ["/bin/bash", "-c"]
    command     = <<-EOT
      for bucket in "${self.triggers_replace[0]}" "${self.triggers_replace[1]}"; do
        aws s3 rm "s3://$bucket" --recursive ${self.triggers_replace[2]} >/dev/null 2>&1 || true
        aws s3api delete-bucket --bucket "$bucket" ${self.triggers_replace[2]} >/dev/null 2>&1 || true
      done
    EOT
  }
}
