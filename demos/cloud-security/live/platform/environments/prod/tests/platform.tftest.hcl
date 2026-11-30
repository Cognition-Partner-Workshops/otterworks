mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }

  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }

  mock_data "aws_region" {
    defaults = { region = "us-east-1" }
  }
}

variables {
  run_token         = "lp-20000101-xx"
  started_at        = "2000-01-01T00:00:00Z"
  worker_ami        = "ami-00000000000000000"
  worker_image_uri  = "000000000000.dkr.ecr.us-east-1.amazonaws.com/reconciliation:review"
  oidc_provider_arn = "arn:aws:iam::000000000000:oidc-provider/issuer.example.invalid"
  oidc_issuer       = "issuer.example.invalid"
  database_password = "mock-plan-input-not-a-credential"
  access = {
    deploy_oidc_provider_arn               = "arn:aws:iam::000000000000:oidc-provider/ci.example.invalid"
    deploy_oidc_subject                    = "pipeline:mock-deploy"
    reconciliation_ecs_cluster_arn         = "arn:aws:ecs:us-east-1:000000000000:cluster/mock-reconciliation"
    reconciliation_ecs_task_definition_arn = "arn:aws:ecs:us-east-1:000000000000:task-definition/mock-reconciliation:1"
    pass_role_services = {
      export = "lambda.amazonaws.com"
      ingest = "ecs-tasks.amazonaws.com"
      batch  = "ecs-tasks.amazonaws.com"
    }
    exports_prefix = "mock-exports/"
    batch_key_arn  = "arn:aws:kms:us-east-1:000000000000:key/00000000-0000-0000-0000-000000000000"
  }
}

run "production_topology_plans" {
  command = plan
}

run "access_policies_are_scoped" {
  command = apply

  module {
    source = "../../modules/iam"
  }

  variables {
    name = "lp-20000101-xx-payments"
  }

  override_resource {
    target = aws_iam_role.workload["export"]
    values = { arn = "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-export" }
  }

  override_resource {
    target = aws_iam_role.workload["ingest"]
    values = { arn = "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-ingest" }
  }

  override_resource {
    target = aws_iam_role.workload["batch"]
    values = { arn = "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-batch" }
  }

  assert {
    condition = one(jsondecode(aws_iam_role.deploy.assume_role_policy).Statement) == jsondecode(jsonencode({
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = var.access.deploy_oidc_provider_arn }
      Condition = { StringEquals = {
        "ci.example.invalid:sub" = var.access.deploy_oidc_subject
        "ci.example.invalid:aud" = "sts.amazonaws.com"
      } }
    }))
    error_message = "Only the approved CI OIDC subject and STS audience should be trusted."
  }

  assert {
    condition = length(aws_iam_role.workload) == 6 && alltrue([
      for role, binding in {
        reconcile = "reconciliation"
        batch     = "batch-export"
        export    = "audit-export"
        ingest    = "ledger-ingest"
        ledger    = "ledger-reader"
        reporting = "reporting"
        } : one(jsondecode(aws_iam_role.workload[role].assume_role_policy).Statement) == jsondecode(jsonencode({
          Effect    = "Allow"
          Action    = "sts:AssumeRoleWithWebIdentity"
          Principal = { Federated = var.oidc_provider_arn }
          Condition = { StringEquals = {
            "${var.oidc_issuer}:sub" = "system:serviceaccount:payments:${binding}"
            "${var.oidc_issuer}:aud" = "sts.amazonaws.com"
          } }
      }))
    ])
    error_message = "Each workload role must trust only its designated service account with the STS audience."
  }

  assert {
    condition = {
      for statement in jsondecode(aws_iam_role_policy.deploy.policy).Statement : statement.Sid => statement
      } == jsondecode(jsonencode(merge({
        DeployExportWorker = {
          Sid      = "DeployExportWorker"
          Effect   = "Allow"
          Action   = ["lambda:UpdateFunctionCode", "lambda:GetFunction"]
          Resource = "arn:aws:lambda:us-east-1:000000000000:function:${var.name}-export-worker"
        }
        RunReconciliationTask = {
          Sid       = "RunReconciliationTask"
          Effect    = "Allow"
          Action    = "ecs:RunTask"
          Resource  = var.access.reconciliation_ecs_task_definition_arn
          Condition = { ArnEquals = { "ecs:cluster" = var.access.reconciliation_ecs_cluster_arn } }
        }
        ReadReconciliationTaskStatus = {
          Sid       = "ReadReconciliationTaskStatus"
          Effect    = "Allow"
          Action    = "ecs:DescribeTasks"
          Resource  = "arn:aws:ecs:us-east-1:000000000000:task/mock-reconciliation/*"
          Condition = { ArnEquals = { "ecs:cluster" = var.access.reconciliation_ecs_cluster_arn } }
        }
        }, {
        for role, service in var.access.pass_role_services : "Pass${title(role)}Role" => {
          Sid       = "Pass${title(role)}Role"
          Effect    = "Allow"
          Action    = "iam:PassRole"
          Resource  = "arn:aws:iam::000000000000:role/${var.name}-${role}"
          Condition = { StringEquals = { "iam:PassedToService" = service } }
        }
    })))
    error_message = "CI must be limited to the approved deployment resources and role/service pairs, without any wildcard action."
  }

  assert {
    condition = aws_iam_role.break_glass.max_session_duration == 3600 && (
      one(jsondecode(aws_iam_role.break_glass.assume_role_policy).Statement).Condition.Bool["aws:MultiFactorAuthPresent"] == "true" &&
      one(jsondecode(aws_iam_role.break_glass.assume_role_policy).Statement).Condition.NumericLessThanEquals["aws:MultiFactorAuthAge"] == "3600"
    )
    error_message = "Break-glass access requires recent MFA and cannot exceed one hour."
  }

  assert {
    condition = jsondecode(aws_iam_role_policy.reconciliation_exports.policy).Statement == jsondecode(jsonencode([
      {
        Sid       = "ListExportPrefix"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = "arn:aws:s3:::${var.name}-reconciliation-exports"
        Condition = { StringLike = { "s3:prefix" = "mock-exports/*" } }
      },
      {
        Sid      = "ReadWriteExportObjects"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "arn:aws:s3:::${var.name}-reconciliation-exports/mock-exports/*"
      }
    ]))
    error_message = "Reconciliation must be able to list only the approved prefix and read or write only its objects."
  }

  assert {
    condition = one(jsondecode(aws_iam_role_policy.batch_key.policy).Statement) == jsondecode(jsonencode({
      Effect   = "Allow"
      Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
      Resource = var.access.batch_key_arn
    }))
    error_message = "Batch must be limited to decrypt and data key generation on the approved key."
  }

  assert {
    condition = jsondecode(aws_iam_role_policy.lambda.policy).Statement == jsondecode(jsonencode([
      {
        Sid      = "ConsumeReconciliationQueue"
        Effect   = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        Resource = "arn:aws:sqs:us-east-1:000000000000:${var.name}-reconciliation"
      },
      {
        Sid      = "WriteExportWorkerLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "arn:aws:logs:us-east-1:000000000000:log-group:/aws/lambda/${var.name}-export-worker:log-stream:*"
      }
    ]))
    error_message = "The export worker's policy must grant only runtime access to its own queue and log streams."
  }
}
