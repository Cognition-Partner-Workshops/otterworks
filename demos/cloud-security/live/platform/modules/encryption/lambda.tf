resource "aws_lambda_function" "export_worker" {
  function_name = "${var.name}-export-worker"
  role          = var.lambda_role_arn
  package_type  = "Image"
  image_uri     = var.worker_image_uri

  environment {
    variables = {
      DB_HOST       = aws_db_instance.reconciliation.address
      DB_SECRET_ARN = var.db_secret_arn
      QUEUE_URL     = aws_sqs_queue.reconciliation.url
    }
  }

  depends_on = [aws_iam_role_policy.export_worker_db_secret]
}

resource "aws_secretsmanager_secret" "partner_api" {
  name                    = "${var.name}/partner-api"
  recovery_window_in_days = 7
}
