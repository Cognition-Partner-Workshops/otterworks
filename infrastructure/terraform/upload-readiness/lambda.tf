data "archive_file" "processor" {
  type        = "zip"
  source_file = "${path.module}/lambda/processor.py"
  output_path = "${path.module}/.terraform/readiness-processor.zip"
}

resource "aws_cloudwatch_log_group" "processor" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 7
}

resource "aws_lambda_function" "processor" {
  function_name    = local.function_name
  role             = aws_iam_role.processor.arn
  filename         = data.archive_file.processor.output_path
  source_code_hash = data.archive_file.processor.output_base64sha256
  runtime          = "python3.12"
  handler          = "processor.lambda_handler"
  timeout          = 20
  memory_size      = 256

  environment {
    variables = {
      FILE_METADATA_TABLE = local.metadata_table
      UPLOAD_BUCKET       = aws_s3_bucket.uploads.id
      MAX_RECEIVE_COUNT   = tostring(local.max_receive_count)
    }
  }

  tracing_config {
    mode = "Active"
  }

  depends_on = [aws_iam_role_policy.processor]
}

resource "aws_lambda_event_source_mapping" "readiness" {
  event_source_arn        = aws_sqs_queue.readiness.arn
  function_name           = aws_lambda_function.processor.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
}
