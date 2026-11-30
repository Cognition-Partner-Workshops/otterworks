resource "aws_lambda_function" "export_worker" {
  function_name = "${var.name}-export-worker"
  role          = var.lambda_role_arn
  package_type  = "Image"
  image_uri     = var.worker_image_uri

  dynamic "vpc_config" {
    for_each = var.export_worker_vpc == null ? [] : [var.export_worker_vpc]
    content {
      subnet_ids         = vpc_config.value.subnet_ids
      security_group_ids = vpc_config.value.security_group_ids
    }
  }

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
