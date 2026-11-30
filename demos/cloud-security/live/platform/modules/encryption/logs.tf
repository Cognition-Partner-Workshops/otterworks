locals {
  worker_name      = "${var.name}-export-worker"
  worker_log_group = "/aws/lambda/${local.worker_name}"
}

resource "aws_cloudwatch_log_group" "export_worker" {
  name              = local.worker_log_group
  kms_key_id        = aws_kms_key.operations.arn
  retention_in_days = 30
}
