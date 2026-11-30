locals {
  pre_traffic_hook_enabled = var.enable_codedeploy_pre_traffic_hook && length(var.contexts) > 0
  pre_traffic_hook_name    = "${local.name}-pre-traffic-hook"
  codedeploy_rollback_alarms = length(var.contexts) > 0 ? distinct(concat(
    [aws_cloudwatch_metric_alarm.api_5xx_rate.alarm_name, aws_cloudwatch_metric_alarm.lambda_errors[0].alarm_name],
    var.extra_rollback_alarm_names,
  )) : []
}

# Canary deployments. Each context function has a published version behind the alias "live", the
# HTTP API integrates with the alias, and CodeDeploy moves the alias. Terraform creates the alias on
# the first published version and then leaves its version and routing to CodeDeploy.
resource "aws_lambda_alias" "live" {
  for_each         = aws_lambda_function.context
  name             = "live"
  description      = "Traffic-serving version of ${each.value.function_name}, moved by CodeDeploy"
  function_name    = each.value.function_name
  function_version = each.value.version

  lifecycle {
    ignore_changes = [function_version, routing_config]
  }
}

resource "aws_iam_role" "codedeploy" {
  name        = "${local.name}-codedeploy"
  description = "CodeDeploy service role for the ${local.name} Lambda canaries"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "codedeploy.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = local.account } }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "codedeploy" {
  role       = aws_iam_role.codedeploy.name
  policy_arn = "${local.arn_scope}:iam::aws:policy/service-role/AWSCodeDeployRoleForLambdaLimited"
}

resource "aws_codedeploy_app" "this" {
  name             = local.name
  compute_platform = "Lambda"
}

data "archive_file" "pre_traffic_hook" {
  count       = local.pre_traffic_hook_enabled ? 1 : 0
  type        = "zip"
  source_file = "${path.module}/pre_traffic_hook/handler.py"
  output_path = "${path.module}/.build/pre-traffic-hook.zip"
}

resource "aws_cloudwatch_log_group" "pre_traffic_hook" { # nosemgrep: terraform.aws.security.aws-cloudwatch-log-group-unencrypted.aws-cloudwatch-log-group-unencrypted
  count             = local.pre_traffic_hook_enabled ? 1 : 0
  name              = "/aws/lambda/${local.pre_traffic_hook_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "pre_traffic_hook" {
  count              = local.pre_traffic_hook_enabled ? 1 : 0
  name               = local.pre_traffic_hook_name
  description        = "Execution role for the ${local.name} CodeDeploy BeforeAllowTraffic hook"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "pre_traffic_hook" {
  count = local.pre_traffic_hook_enabled ? 1 : 0

  statement {
    sid       = "WriteOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.pre_traffic_hook[0].arn}:*"]
  }

  statement {
    sid = "ReportCodeDeployHookStatus"
    actions = [
      "codedeploy:GetDeployment",
      "codedeploy:PutLifecycleEventHookExecutionStatus",
    ]
    resources = [
      aws_codedeploy_app.this.arn,
      "${local.arn_scope}:codedeploy:${var.region}:${local.account}:deploymentgroup:${aws_codedeploy_app.this.name}/*",
    ]
  }

  statement {
    sid = "ReadCodeDeployTargets"
    actions = [
      "codedeploy:ListDeploymentTargets",
      "codedeploy:GetDeploymentTarget",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "ListTargetVersions"
    actions   = ["lambda:ListVersionsByFunction"]
    resources = [for fn in aws_lambda_function.context : fn.arn]
  }

  statement {
    sid       = "InvokeTargetVersions"
    actions   = ["lambda:InvokeFunction"]
    resources = [for fn in aws_lambda_function.context : "${fn.arn}:*"]
  }
}

resource "aws_iam_role_policy" "pre_traffic_hook" {
  count  = local.pre_traffic_hook_enabled ? 1 : 0
  name   = local.pre_traffic_hook_name
  role   = aws_iam_role.pre_traffic_hook[0].id
  policy = data.aws_iam_policy_document.pre_traffic_hook[0].json
}

resource "aws_lambda_function" "pre_traffic_hook" { # nosemgrep: terraform.aws.security.aws-lambda-x-ray-tracing-not-active.aws-lambda-x-ray-tracing-not-active
  count            = local.pre_traffic_hook_enabled ? 1 : 0
  function_name    = local.pre_traffic_hook_name
  description      = "CodeDeploy BeforeAllowTraffic probe for ${local.name} Lambda versions"
  role             = aws_iam_role.pre_traffic_hook[0].arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.pre_traffic_hook[0].output_path
  source_code_hash = data.archive_file.pre_traffic_hook[0].output_base64sha256
  memory_size      = 256
  timeout          = 30
  architectures    = ["x86_64"]

  environment { # nosemgrep: terraform.aws.security.aws-lambda-environment-unencrypted.aws-lambda-environment-unencrypted
    variables = merge(
      {
        ALLOWED_FUNCTION_PREFIX = "${local.name}-"
      },
      length(var.pre_traffic_probe_paths) > 0 ? {
        PROBE_PATHS_JSON = jsonencode(var.pre_traffic_probe_paths)
      } : {},
    )
  }

  depends_on = [aws_cloudwatch_log_group.pre_traffic_hook, aws_iam_role_policy.pre_traffic_hook]
}

data "aws_iam_policy_document" "codedeploy_invoke_pre_traffic_hook" {
  count = local.pre_traffic_hook_enabled ? 1 : 0

  statement {
    sid       = "InvokePreTrafficHook"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.pre_traffic_hook[0].arn]
  }
}

resource "aws_iam_role_policy" "codedeploy_invoke_pre_traffic_hook" {
  count  = local.pre_traffic_hook_enabled ? 1 : 0
  name   = "${local.name}-codedeploy-pre-traffic-hook"
  role   = aws_iam_role.codedeploy.id
  policy = data.aws_iam_policy_document.codedeploy_invoke_pre_traffic_hook[0].json
}

resource "aws_codedeploy_deployment_group" "context" {
  for_each               = var.contexts
  app_name               = aws_codedeploy_app.this.name
  deployment_group_name  = each.key
  service_role_arn       = aws_iam_role.codedeploy.arn
  deployment_config_name = var.deployment_config_name

  deployment_style {
    deployment_option = "WITH_TRAFFIC_CONTROL"
    deployment_type   = "BLUE_GREEN"
  }

  auto_rollback_configuration {
    enabled = true
    events  = ["DEPLOYMENT_FAILURE", "DEPLOYMENT_STOP_ON_ALARM"]
  }

  alarm_configuration {
    enabled                   = true
    ignore_poll_alarm_failure = false
    alarms                    = local.codedeploy_rollback_alarms
  }

  depends_on = [
    aws_iam_role_policy_attachment.codedeploy,
    aws_iam_role_policy.codedeploy_invoke_pre_traffic_hook,
  ]
}
