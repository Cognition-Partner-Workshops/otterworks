resource "aws_lambda_function" "export_worker" {
  function_name = local.worker_name
  role          = var.lambda_role_arn
  package_type  = "Image"
  image_uri     = var.worker_image_uri

  depends_on = [aws_cloudwatch_log_group.export_worker]

  environment {
    variables = {
      DB_HOST     = aws_db_instance.reconciliation.address
      DB_PASSWORD = var.database_password
      QUEUE_URL   = aws_sqs_queue.reconciliation.url
    }
  }
}

resource "aws_secretsmanager_secret" "partner_api" {
  name                    = "${var.name}/partner-api"
  recovery_window_in_days = 7
}
