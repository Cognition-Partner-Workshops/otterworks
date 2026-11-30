variable "feedback_private_api" {
  description = "Deploy the Wave 1 feedback intake and private REST stage, without changing the original HTTP API."
  type        = bool
  default     = false
}

locals {
  feedback_enabled = var.private && var.feedback_private_api
  feedback_source  = "otterworks.portal.feedback"
  feedback_type    = "FeedbackSubmitted.v1"
  feedback_functions = local.feedback_enabled ? {
    api      = { suffix = "feedback-api", handler = "feedback.api_handler", timeout = 29 }
    consumer = { suffix = "feedback-consumer", handler = "feedback.consumer_handler", timeout = 30 }
  } : {}
}

resource "terraform_data" "feedback_schema" {
  count            = local.feedback_enabled ? 1 : 0
  triggers_replace = [terraform_data.schema.id, filesha256("${path.module}/feedback.sql")]

  provisioner "local-exec" {
    command = "${path.module}/apply-schema.sh"
    environment = {
      CLUSTER_ARN = aws_rds_cluster.this.arn
      SECRET_ARN  = aws_secretsmanager_secret.db.arn
      DATABASE    = aws_rds_cluster.this.database_name
      SQL_FILE    = "${path.module}/feedback.sql"
      AWS_REGION  = var.region
    }
  }
}

resource "aws_cloudwatch_event_bus" "feedback" {
  count = local.feedback_enabled ? 1 : 0
  name  = "${local.name}-feedback"
}

resource "aws_cloudwatch_event_rule" "feedback" {
  count          = local.feedback_enabled ? 1 : 0
  name           = "${local.name}-feedback-submitted"
  event_bus_name = aws_cloudwatch_event_bus.feedback[0].name
  event_pattern = jsonencode({
    source        = [local.feedback_source]
    "detail-type" = [local.feedback_type]
  })
}

resource "aws_sqs_queue" "feedback_dlq" {
  count                     = local.feedback_enabled ? 1 : 0
  name                      = "${local.name}-feedback-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "feedback" {
  count                      = local.feedback_enabled ? 1 : 0
  name                       = "${local.name}-feedback"
  message_retention_seconds  = 345600
  visibility_timeout_seconds = 180
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.feedback_dlq[0].arn
    maxReceiveCount     = 5
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "feedback" {
  count     = local.feedback_enabled ? 1 : 0
  queue_url = aws_sqs_queue.feedback_dlq[0].url
  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.feedback[0].arn]
  })
}

resource "aws_sqs_queue_policy" "feedback_events" {
  for_each  = local.feedback_enabled ? toset(["queue", "dlq"]) : toset([])
  queue_url = each.key == "queue" ? aws_sqs_queue.feedback[0].url : aws_sqs_queue.feedback_dlq[0].url
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "events.amazonaws.com" }
      Action    = "sqs:SendMessage"
      Resource  = each.key == "queue" ? aws_sqs_queue.feedback[0].arn : aws_sqs_queue.feedback_dlq[0].arn
      Condition = { ArnEquals = { "aws:SourceArn" = aws_cloudwatch_event_rule.feedback[0].arn } }
    }]
  })
}

resource "aws_cloudwatch_event_target" "feedback" {
  count          = local.feedback_enabled ? 1 : 0
  event_bus_name = aws_cloudwatch_event_bus.feedback[0].name
  rule           = aws_cloudwatch_event_rule.feedback[0].name
  target_id      = "feedback-queue"
  arn            = aws_sqs_queue.feedback[0].arn

  dead_letter_config {
    arn = aws_sqs_queue.feedback_dlq[0].arn
  }

  depends_on = [aws_sqs_queue_policy.feedback_events]
}

data "archive_file" "feedback" {
  count       = local.feedback_enabled ? 1 : 0
  type        = "zip"
  source_file = "${path.module}/../../../services/legacy-portal-lambda/feedback/src/feedback.py"
  output_path = "${path.module}/.build/feedback-${local.name}.zip"
}

resource "aws_cloudwatch_log_group" "feedback_lambda" {
  for_each          = local.feedback_functions
  name              = "/aws/lambda/${local.name}-${each.value.suffix}"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "feedback" {
  for_each           = local.feedback_functions
  name               = "${local.name}-${each.value.suffix}"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "feedback" {
  for_each = local.feedback_functions
  name     = "${local.name}-${each.value.suffix}"
  role     = aws_iam_role.feedback[each.key].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.feedback_lambda[each.key].arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["rds-data:ExecuteStatement"]
        Resource = aws_rds_cluster.this.arn
      },
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = aws_secretsmanager_secret.db.arn
      }
      ], each.key == "api" ? [{
        Effect   = "Allow"
        Action   = ["events:PutEvents"]
        Resource = aws_cloudwatch_event_bus.feedback[0].arn
        }] : [{
        Effect   = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        Resource = aws_sqs_queue.feedback[0].arn
    }])
  })
}

resource "aws_lambda_function" "feedback" {
  for_each         = local.feedback_functions
  function_name    = "${local.name}-${each.value.suffix}"
  role             = aws_iam_role.feedback[each.key].arn
  runtime          = "python3.12"
  handler          = each.value.handler
  timeout          = each.value.timeout
  filename         = data.archive_file.feedback[0].output_path
  source_code_hash = data.archive_file.feedback[0].output_base64sha256
  publish          = true

  environment {
    variables = merge({
      CLUSTER_ARN = aws_rds_cluster.this.arn
      SECRET_ARN  = aws_secretsmanager_secret.db.arn
      DB_NAME     = aws_rds_cluster.this.database_name
      RUN_TOKEN   = var.run_token
    }, each.key == "api" ? { FEEDBACK_BUS_ARN = aws_cloudwatch_event_bus.feedback[0].arn } : {})
  }

  lifecycle {
    precondition {
      condition = !var.attach_builder_policy && try(
        var.run_token != "lp-20261130-mf" || timecmp("${var.expires}T00:00:00Z", "2026-12-03T00:00:00Z") <= 0,
        false
      ) && can(formatdate("YYYY-MM-DD", "${var.expires}T00:00:00Z"))
      error_message = "The feedback stack requires attach_builder_policy=false and an explicit YYYY-MM-DD expiry (no later than 2026-12-03 for lp-20261130-mf)."
    }
  }

  depends_on = [aws_iam_role_policy.feedback, terraform_data.feedback_schema]
}

resource "aws_lambda_alias" "feedback" {
  for_each         = aws_lambda_function.feedback
  name             = "live"
  function_name    = each.value.function_name
  function_version = each.value.version
}

resource "aws_lambda_event_source_mapping" "feedback" {
  count                   = local.feedback_enabled ? 1 : 0
  event_source_arn        = aws_sqs_queue.feedback[0].arn
  function_name           = aws_lambda_alias.feedback["consumer"].arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
}

output "feedback_event_path" {
  value = local.feedback_enabled ? {
    bus_arn       = aws_cloudwatch_event_bus.feedback[0].arn
    rule_arn      = aws_cloudwatch_event_rule.feedback[0].arn
    queue_url     = aws_sqs_queue.feedback[0].url
    dlq_url       = aws_sqs_queue.feedback_dlq[0].url
    aliases       = { for name, alias in aws_lambda_alias.feedback : name => alias.arn }
    mapping_id    = aws_lambda_event_source_mapping.feedback[0].uuid
    consumer_logs = aws_cloudwatch_log_group.feedback_lambda["consumer"].name
  } : null
}
