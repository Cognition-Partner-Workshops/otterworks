resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${var.name}"
  retention_in_days = var.log_retention
}

resource "aws_iam_role" "lambda" {
  name = var.name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "lambda" {
  name = var.name
  role = aws_iam_role.lambda.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.lambda.arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = "rds-data:ExecuteStatement"
        Resource = var.cluster_arn
      },
      {
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = var.database_secret
      },
    ]
  })
}

resource "aws_lambda_function" "preferences" {
  function_name    = var.name
  runtime          = "java21"
  handler          = "com.otterworks.legacyportal.lambda.preferences.PreferencesHandler::handleRequest"
  role             = aws_iam_role.lambda.arn
  filename         = var.jar_path
  source_code_hash = filebase64sha256(var.jar_path)
  memory_size      = var.memory_size
  timeout          = 29
  publish          = true

  environment {
    variables = {
      DB_NAME     = var.database_name
      DB_SCHEMA   = "user_preferences"
      CLUSTER_ARN = var.cluster_arn
      SECRET_ARN  = var.database_secret
    }
  }

  depends_on = [aws_iam_role_policy.lambda]
}

resource "aws_lambda_alias" "live" {
  name             = "live"
  function_name    = aws_lambda_function.preferences.function_name
  function_version = aws_lambda_function.preferences.version
}
