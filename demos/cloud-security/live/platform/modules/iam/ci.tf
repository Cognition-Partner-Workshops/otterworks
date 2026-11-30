resource "aws_iam_role" "deploy" {
  name = "${var.name}-deploy"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Action = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = "arn:${local.partition}:iam::${local.account_id}:oidc-provider/${local.github_issuer}" }
      Condition = {
        StringEquals = {
          "${local.github_issuer}:aud" = "sts.amazonaws.com"
          "${local.github_issuer}:sub" = var.github_subject
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "deploy" {
  name = "pipeline-deploy"
  role = aws_iam_role.deploy.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      {
        Sid      = "DeployExportWorker"
        Effect   = "Allow"
        Action   = ["lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration", "lambda:GetFunctionConfiguration"]
        Resource = local.worker_arn
      },
      {
        Sid       = "PassExportRole"
        Effect    = "Allow"
        Action    = ["iam:PassRole"]
        Resource  = aws_iam_role.lambda.arn
        Condition = { StringEquals = { "iam:PassedToService" = "lambda.amazonaws.com" } }
      },
      ], flatten([for bindings in var.access_bindings[*] : [
        {
          Sid       = "RunReconciliationTask"
          Effect    = "Allow"
          Action    = ["ecs:RunTask"]
          Resource  = bindings.ecs_task_definition_arn
          Condition = { ArnEquals = { "ecs:cluster" = bindings.ecs_cluster_arn } }
        },
        {
          Sid      = "ReadReconciliationTaskStatus"
          Effect   = "Allow"
          Action   = ["ecs:DescribeTasks"]
          Resource = "${replace(bindings.ecs_cluster_arn, ":cluster/", ":task/")}/*"
        },
        {
          Sid       = "PassReconciliationTaskRoles"
          Effect    = "Allow"
          Action    = ["iam:PassRole"]
          Resource  = [bindings.ingest_ecs_role_arn, bindings.batch_ecs_role_arn]
          Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
        }
    ]]))
  })
}

resource "aws_iam_role" "break_glass" {
  name                 = "${var.name}-break-glass"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Action = "sts:AssumeRole"
      Principal = { AWS = local.account_root }
      Condition = { Bool = { "aws:MultiFactorAuthPresent" = "true" } }
    }]
  })
}
