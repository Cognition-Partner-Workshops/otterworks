resource "aws_iam_role" "lambda" {
  name = "${var.name}-payment-worker"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Action = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "lambda" {
  name = "export-worker"
  role = aws_iam_role.lambda.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadDatabaseSecret"
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = local.database_secret_arn
      },
      {
        Sid      = "ConsumeReconciliationQueue"
        Effect   = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes"]
        Resource = local.reconciliation_queue_arn
      },
      {
        Sid      = "DecryptQueueAndSecret"
        Effect   = "Allow"
        Action   = "kms:Decrypt"
        Resource = local.account_keys_arn
        Condition = {
          "ForAnyValue:StringEquals" = { "kms:ResourceAliases" = local.reconciliation_key_alias }
          StringEquals = {
            "kms:ViaService" = ["sqs.${local.region}.amazonaws.com", "secretsmanager.${local.region}.amazonaws.com"]
          }
        }
      },
      {
        Sid      = "WriteOwnLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${local.export_worker_log_group}:log-stream:*"
      }
    ]
  })
}
