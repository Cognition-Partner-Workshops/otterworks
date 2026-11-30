resource "aws_iam_role" "deploy" {
  name = "${var.name}-deploy"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "PipelineWebIdentity"
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = local.ci_oidc_provider_arn }
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = var.ci_oidc_subjects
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
    Statement = concat(
      [
        {
          Sid      = "UpdateExportWorker"
          Effect   = "Allow"
          Action   = ["lambda:UpdateFunctionCode", "lambda:GetFunction", "lambda:GetFunctionConfiguration"]
          Resource = local.export_worker_function_arn
        },
        {
          Sid      = "PullExportWorkerImage"
          Effect   = "Allow"
          Action   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
          Resource = "arn:${format(local.arn_prefix, "ecr")}:repository/${var.worker_image_repository}"
        },
        {
          Sid      = "StartReconciliationTask"
          Effect   = "Allow"
          Action   = "ecs:RunTask"
          Resource = "arn:${format(local.arn_prefix, "ecs")}:task-definition/${local.reconciliation_family}:*"
        },
        {
          Sid      = "ReadReconciliationTaskStatus"
          Effect   = "Allow"
          Action   = "ecs:DescribeTasks"
          Resource = "arn:${format(local.arn_prefix, "ecs")}:task/*"
        }
      ],
      [
        for role, service in var.passed_role_services : {
          Sid       = "Pass${title(role)}Role"
          Effect    = "Allow"
          Action    = "iam:PassRole"
          Resource  = "arn:${local.partition}:iam::${local.account_id}:role/${aws_iam_role.workload[role].name}"
          Condition = { StringEquals = { "iam:PassedToService" = service } }
        }
      ]
    )
  })
}

resource "aws_iam_role" "break_glass" {
  name                 = "${var.name}-break-glass"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "MfaBackedEmergencyAccess"
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { AWS = length(var.break_glass_principal_arns) > 0 ? var.break_glass_principal_arns : [local.account_root] }
      Condition = {
        Bool            = { "aws:MultiFactorAuthPresent" = "true" }
        NumericLessThan = { "aws:MultiFactorAuthAge" = "3600" }
      }
    }]
  })
}
