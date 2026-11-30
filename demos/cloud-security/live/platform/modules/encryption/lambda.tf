resource "aws_lambda_function" "export_worker" {
  function_name = "${var.name}-export-worker"
  role          = var.lambda_role_arn
  package_type  = "Image"
  image_uri     = var.worker_image_uri

  environment {
    variables = {
      DB_HOST       = aws_db_instance.reconciliation.address
      DB_SECRET_ARN = aws_secretsmanager_secret.database.arn
      QUEUE_URL     = aws_sqs_queue.reconciliation.url
    }
  }

  depends_on = [aws_cloudwatch_log_group.export_worker]
}

resource "aws_secretsmanager_secret" "database" {
  name                    = "${var.name}/database"
  description             = "Reconciliation ledger credential read by the export worker"
  kms_key_id              = aws_kms_key.reconciliation.arn
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "database" {
  secret_id = aws_secretsmanager_secret.database.id
  secret_string = jsonencode({
    engine   = "postgres"
    host     = aws_db_instance.reconciliation.address
    port     = aws_db_instance.reconciliation.port
    dbname   = aws_db_instance.reconciliation.db_name
    username = aws_db_instance.reconciliation.username
    password = var.database_password
  })
}

resource "aws_secretsmanager_secret" "partner_api" {
  name                    = "${var.name}/partner-api"
  kms_key_id              = aws_kms_key.reconciliation.arn
  recovery_window_in_days = 7
}
