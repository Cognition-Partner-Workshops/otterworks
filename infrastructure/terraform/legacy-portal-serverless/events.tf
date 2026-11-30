# Event-driven publish: the announcements function puts announcement.published on the run's bus
# after each create or publish; a rule hands each event to the consumer, which writes one item.
locals {
  bus_name           = "otterworks-${local.name}"
  notifications_name = "otterworks-${local.name}-notifications"
  consumer_name      = "${local.name}-notifications"
}

resource "aws_cloudwatch_event_bus" "this" {
  count = var.enable_legacy_extras ? 1 : 0
  name  = local.bus_name
}

resource "aws_dynamodb_table" "notifications" { # nosemgrep: terraform.aws.security.aws-dynamodb-table-unencrypted.aws-dynamodb-table-unencrypted
  count        = var.enable_legacy_extras ? 1 : 0
  name         = local.notifications_name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "eventId"

  attribute {
    name = "eventId"
    type = "S"
  }

  server_side_encryption {
    enabled = true
  }
}

data "archive_file" "consumer" {
  count       = var.enable_legacy_extras ? 1 : 0
  type        = "zip"
  source_file = "${path.module}/consumer/handler.py"
  output_path = "${path.module}/.build/consumer.zip"
}

resource "aws_iam_role" "consumer" {
  count              = var.enable_legacy_extras ? 1 : 0
  name               = "${local.name}-consumer"
  description        = "Execution role of the ${local.name} notifications consumer"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "consumer" {
  count = var.enable_legacy_extras ? 1 : 0
  statement {
    sid       = "WriteOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.consumer[0].arn}:*"]
  }

  statement {
    sid       = "PutNotification"
    actions   = ["dynamodb:PutItem"]
    resources = [aws_dynamodb_table.notifications[0].arn]
  }
}

resource "aws_iam_role_policy" "consumer" {
  count  = var.enable_legacy_extras ? 1 : 0
  name   = "${local.name}-consumer"
  role   = aws_iam_role.consumer[0].id
  policy = data.aws_iam_policy_document.consumer[0].json
}

resource "aws_cloudwatch_log_group" "consumer" { # nosemgrep: terraform.aws.security.aws-cloudwatch-log-group-unencrypted.aws-cloudwatch-log-group-unencrypted
  count             = var.enable_legacy_extras ? 1 : 0
  name              = "/aws/lambda/${local.consumer_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "consumer" { # nosemgrep: terraform.aws.security.aws-lambda-x-ray-tracing-not-active.aws-lambda-x-ray-tracing-not-active
  count            = var.enable_legacy_extras ? 1 : 0
  function_name    = local.consumer_name
  description      = "Writes announcement.published events from ${local.bus_name} to ${local.notifications_name}"
  role             = aws_iam_role.consumer[0].arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.consumer[0].output_path
  source_code_hash = data.archive_file.consumer[0].output_base64sha256
  memory_size      = 128
  timeout          = 10

  environment { # nosemgrep: terraform.aws.security.aws-lambda-environment-unencrypted.aws-lambda-environment-unencrypted
    variables = {
      TABLE_NAME = aws_dynamodb_table.notifications[0].name
    }
  }

  depends_on = [aws_cloudwatch_log_group.consumer, aws_iam_role_policy.consumer]
}

resource "aws_cloudwatch_event_rule" "announcement_published" {
  count          = var.enable_legacy_extras ? 1 : 0
  name           = "${local.name}-announcement-published"
  description    = "announcement.published from the ${local.name} announcements function"
  event_bus_name = aws_cloudwatch_event_bus.this[0].name

  event_pattern = jsonencode({
    source      = ["otterworks.legacy-portal"]
    detail-type = ["announcement.published"]
  })
}

resource "aws_cloudwatch_event_target" "consumer" {
  count          = var.enable_legacy_extras ? 1 : 0
  rule           = aws_cloudwatch_event_rule.announcement_published[0].name
  event_bus_name = aws_cloudwatch_event_bus.this[0].name
  target_id      = "notifications-consumer"
  arn            = aws_lambda_function.consumer[0].arn

  retry_policy {
    maximum_retry_attempts       = 4
    maximum_event_age_in_seconds = 3600
  }
}

resource "aws_lambda_permission" "consumer" {
  count         = var.enable_legacy_extras ? 1 : 0
  statement_id  = "AllowAnnouncementPublishedRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.consumer[0].function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.announcement_published[0].arn
}

moved {
  from = aws_cloudwatch_event_bus.this
  to   = aws_cloudwatch_event_bus.this[0]
}

moved {
  from = aws_dynamodb_table.notifications
  to   = aws_dynamodb_table.notifications[0]
}

moved {
  from = aws_iam_role.consumer
  to   = aws_iam_role.consumer[0]
}

moved {
  from = aws_iam_role_policy.consumer
  to   = aws_iam_role_policy.consumer[0]
}

moved {
  from = aws_cloudwatch_log_group.consumer
  to   = aws_cloudwatch_log_group.consumer[0]
}

moved {
  from = aws_lambda_function.consumer
  to   = aws_lambda_function.consumer[0]
}

moved {
  from = aws_cloudwatch_event_rule.announcement_published
  to   = aws_cloudwatch_event_rule.announcement_published[0]
}

moved {
  from = aws_cloudwatch_event_target.consumer
  to   = aws_cloudwatch_event_target.consumer[0]
}

moved {
  from = aws_lambda_permission.consumer
  to   = aws_lambda_permission.consumer[0]
}
