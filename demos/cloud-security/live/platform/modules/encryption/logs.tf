resource "aws_cloudwatch_log_group" "export_worker" {
  name              = "/aws/lambda/${aws_lambda_function.export_worker.function_name}"
  kms_key_id        = aws_kms_key.export_logs.arn
  retention_in_days = var.export_log_retention_days
}
