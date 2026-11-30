resource "aws_iam_role" "deploy" {
  name = "${var.name}-deploy"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = var.access.deploy_oidc_provider_arn }
      Condition = {
        StringEquals = {
          "${local.deploy_oidc_condition_key}:sub" = var.access.deploy_oidc_subject
          "${local.deploy_oidc_condition_key}:aud" = "sts.amazonaws.com"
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
        Action   = ["lambda:UpdateFunctionCode", "lambda:GetFunction"]
        Resource = "arn:${local.partition}:lambda:${local.region}:${local.account_id}:function:${local.export_worker_name}"
      },
      {
        Sid       = "RunReconciliationTask"
        Effect    = "Allow"
        Action    = "ecs:RunTask"
        Resource  = var.access.reconciliation_ecs_task_definition_arn
        Condition = { ArnEquals = { "ecs:cluster" = var.access.reconciliation_ecs_cluster_arn } }
      },
      {
        Sid       = "ReadReconciliationTaskStatus"
        Effect    = "Allow"
        Action    = "ecs:DescribeTasks"
        Resource  = "${replace(var.access.reconciliation_ecs_cluster_arn, ":cluster/", ":task/")}/*"
        Condition = { ArnEquals = { "ecs:cluster" = var.access.reconciliation_ecs_cluster_arn } }
      }
      ], [
      for role, service in var.access.pass_role_services : {
        Sid       = "Pass${title(role)}Role"
        Effect    = "Allow"
        Action    = "iam:PassRole"
        Resource  = aws_iam_role.workload[role].arn
        Condition = { StringEquals = { "iam:PassedToService" = service } }
      }
    ])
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
      Condition = {
        Bool                  = { "aws:MultiFactorAuthPresent" = "true" }
        NumericLessThanEquals = { "aws:MultiFactorAuthAge" = "3600" }
      }
    }]
  })
}
