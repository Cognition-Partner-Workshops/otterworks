variable "db_secret_arn" {
  description = "Complete Secrets Manager ARN for the export worker's application database credential."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^arn:aws:secretsmanager:[a-z]{2}(-[a-z]+)+-[0-9]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+-[A-Za-z0-9]{6}$", var.db_secret_arn))
    error_message = "Provide a complete Secrets Manager secret ARN including its six-character suffix, with no wildcards."
  }
}

resource "aws_iam_role_policy" "export_worker_db_secret" {
  name = "export-worker-db-secret"
  role = basename(var.lambda_role_arn)
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "secretsmanager:GetSecretValue"
      Resource = var.db_secret_arn
    }]
  })
}
