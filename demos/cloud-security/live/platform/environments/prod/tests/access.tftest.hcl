mock_provider "aws" {
  mock_data "aws_caller_identity" {
    override_during = plan
    defaults        = { account_id = "000000000000" }
  }

  mock_data "aws_partition" {
    override_during = plan
    defaults        = { partition = "aws" }
  }

  mock_data "aws_region" {
    override_during = plan
    defaults        = { region = "us-east-1" }
  }
}

variables {
  run_token         = "lp-20000101-xx"
  started_at        = "2000-01-01T00:00:00Z"
  worker_ami        = "ami-00000000000000000"
  worker_image_uri  = "000000000000.dkr.ecr.us-east-1.amazonaws.com/reconciliation:review"
  oidc_provider_arn = "arn:aws:iam::000000000000:oidc-provider/issuer.example.invalid"
  oidc_issuer       = "https://issuer.example.invalid"
  database_password = "mock-plan-input-not-a-credential"
  iam_access_bindings = {
    ecs_cluster_arn         = "arn:aws:ecs:us-east-1:000000000000:cluster/reconciliation"
    ecs_task_definition_arn = "arn:aws:ecs:us-east-1:000000000000:task-definition/reconciliation:7"
    ingest_ecs_role_arn     = "arn:aws:iam::000000000000:role/reconciliation-ingest"
    batch_ecs_role_arn      = "arn:aws:iam::000000000000:role/reconciliation-batch"
    exports_prefix          = "reconciliation/"
    reconciliation_key_arn  = "arn:aws:kms:us-east-1:000000000000:key/00000000-0000-0000-0000-000000000000"
    database_secret_arn     = "arn:aws:secretsmanager:us-east-1:000000000000:secret:db/reconciliation-AbCdEf"
  }
}

run "production_access_wiring_plans" {
  command = plan

  override_resource {
    target          = module.iam.aws_iam_role.workload["reporting"]
    override_during = plan
    values          = { arn = "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-reporting" }
  }

  assert {
    condition     = module.iam.reporting_role_arn == "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-reporting"
    error_message = "The reporting job role ARN must be exposed for its service account binding."
  }
}

run "access_policies_are_scoped_to_the_workload_contract" {
  command = plan

  module {
    source = "../../modules/iam"
  }

  variables {
    name             = "lp-20000101-xx-payments"
    github_subject   = "repo:Cognition-Partner-Workshops/otterworks:ref:refs/heads/demo-cloud-security"
    worker_function  = "lp-20000101-xx-payments-export-worker"
    worker_log_group = "/aws/lambda/lp-20000101-xx-payments-export-worker"
    worker_queue     = "lp-20000101-xx-payments-reconciliation"
    exports_bucket   = "lp-20000101-xx-payments-reconciliation-exports"
    access_bindings  = var.iam_access_bindings
  }

  override_resource {
    target          = aws_iam_role.lambda
    override_during = plan
    values          = { arn = "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-payment-worker" }
  }

  assert {
    condition = jsonencode(jsondecode(aws_iam_role.deploy.assume_role_policy).Statement) == jsonencode([{
      Effect    = "Allow", Action = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = "arn:aws:iam::000000000000:oidc-provider/token.actions.githubusercontent.com" }
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = "repo:Cognition-Partner-Workshops/otterworks:ref:refs/heads/demo-cloud-security"
        }
      }
    }])
    error_message = "CI must use GitHub OIDC with the exact repository, branch, and STS audience."
  }

  assert {
    condition = jsonencode(jsondecode(aws_iam_role_policy.deploy.policy).Statement) == jsonencode([
      {
        Sid      = "DeployExportWorker", Effect = "Allow"
        Action   = ["lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration", "lambda:GetFunctionConfiguration"]
        Resource = "arn:aws:lambda:us-east-1:000000000000:function:lp-20000101-xx-payments-export-worker"
      },
      {
        Sid       = "PassExportRole", Effect = "Allow", Action = ["iam:PassRole"]
        Resource  = "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-payment-worker"
        Condition = { StringEquals = { "iam:PassedToService" = "lambda.amazonaws.com" } }
      },
      {
        Sid       = "RunReconciliationTask", Effect = "Allow", Action = ["ecs:RunTask"]
        Resource  = "arn:aws:ecs:us-east-1:000000000000:task-definition/reconciliation:7"
        Condition = { ArnEquals = { "ecs:cluster" = "arn:aws:ecs:us-east-1:000000000000:cluster/reconciliation" } }
      },
      {
        Sid      = "ReadReconciliationTaskStatus", Effect = "Allow", Action = ["ecs:DescribeTasks"]
        Resource = "arn:aws:ecs:us-east-1:000000000000:task/reconciliation/*"
      },
      {
        Sid = "PassReconciliationTaskRoles", Effect = "Allow", Action = ["iam:PassRole"]
        Resource = [
          "arn:aws:iam::000000000000:role/reconciliation-ingest",
          "arn:aws:iam::000000000000:role/reconciliation-batch"
        ]
        Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
      }
    ])
    error_message = "CI must only manage the export Lambda and the reconciliation task, with three service-scoped PassRole grants."
  }

  assert {
    condition = jsonencode(jsondecode(aws_iam_role_policy.lambda.policy).Statement) == jsonencode([
      {
        Sid      = "ConsumeReconciliationQueue", Effect = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        Resource = "arn:aws:sqs:us-east-1:000000000000:lp-20000101-xx-payments-reconciliation"
      },
      {
        Sid      = "WriteExportWorkerLogs", Effect = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "arn:aws:logs:us-east-1:000000000000:log-group:/aws/lambda/lp-20000101-xx-payments-export-worker:log-stream:*"
      },
      {
        Sid      = "ReadDatabaseSecret", Effect = "Allow", Action = ["secretsmanager:GetSecretValue"]
        Resource = "arn:aws:secretsmanager:us-east-1:000000000000:secret:db/reconciliation-AbCdEf"
      }
    ])
    error_message = "The export worker may only consume its queue, write its logs and retrieve its database secret."
  }

  assert {
    condition = jsonencode({
      for name, role in aws_iam_role.workload : name => jsondecode(role.assume_role_policy).Statement
      }) == jsonencode({
      for name, service_account in {
        reconcile = "reconciliation"
        batch     = "batch-export"
        export    = "audit-export"
        ingest    = "ledger-ingest"
        ledger    = "ledger-reader"
        reporting = "reporting"
        } : name => [{
          Effect    = "Allow", Action = "sts:AssumeRoleWithWebIdentity"
          Principal = { Federated = "arn:aws:iam::000000000000:oidc-provider/issuer.example.invalid" }
          Condition = {
            StringEquals = {
              "issuer.example.invalid:aud" = "sts.amazonaws.com"
              "issuer.example.invalid:sub" = "system:serviceaccount:payments:${service_account}"
            }
          }
      }]
    })
    error_message = "Each workload, including reporting, must trust just its own service account and the STS audience."
  }

  assert {
    condition = jsonencode(jsondecode(aws_iam_role_policy.reconciliation_exports[0].policy).Statement) == jsonencode([
      {
        Sid       = "ListExportPrefix", Effect = "Allow", Action = "s3:ListBucket"
        Resource  = "arn:aws:s3:::lp-20000101-xx-payments-reconciliation-exports"
        Condition = { StringLike = { "s3:prefix" = "reconciliation/*" } }
      },
      {
        Sid      = "ReadWriteReconciliationObjects", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"]
        Resource = "arn:aws:s3:::lp-20000101-xx-payments-reconciliation-exports/reconciliation/*"
      }
    ])
    error_message = "Reconciliation must only list its prefix and read or write objects under that prefix."
  }

  assert {
    condition = jsonencode(jsondecode(aws_iam_role_policy.batch_key[0].policy).Statement) == jsonencode([{
      Effect   = "Allow", Action = ["kms:Decrypt", "kms:GenerateDataKey"]
      Resource = "arn:aws:kms:us-east-1:000000000000:key/00000000-0000-0000-0000-000000000000"
    }])
    error_message = "Batch must only be able to decrypt and generate data keys on the reconciliation key."
  }

  assert {
    condition = aws_iam_role.break_glass.max_session_duration == 3600 && jsonencode(jsondecode(aws_iam_role.break_glass.assume_role_policy).Statement) == jsonencode([{
      Effect    = "Allow", Action = "sts:AssumeRole"
      Principal = { AWS = "arn:aws:iam::000000000000:root" }
      Condition = { Bool = { "aws:MultiFactorAuthPresent" = "true" } }
    }])
    error_message = "Emergency access must use MFA-backed sessions of at most one hour."
  }
}
