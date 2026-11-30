resource "aws_cloudwatch_log_group" "export_worker" {
  name              = "/aws/lambda/${var.name}-export-worker"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.reconciliation.arn
}
