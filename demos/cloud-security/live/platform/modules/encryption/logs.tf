resource "aws_cloudwatch_log_group" "export_worker" {
  name = "/aws/lambda/${aws_lambda_function.export_worker.function_name}"
}
