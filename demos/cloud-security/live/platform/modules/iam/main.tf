variable "name" { type = string }
variable "oidc_provider_arn" { type = string }
variable "oidc_issuer" { type = string }
variable "github_subject" {
  type = string

  validation {
    condition     = can(regex("^repo:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+:(ref:refs/heads/|environment:)[A-Za-z0-9_./% -]+$", var.github_subject))
    error_message = "Use one exact GitHub repository branch or environment subject."
  }
}

variable "worker_function" { type = string }
variable "worker_log_group" { type = string }
variable "worker_queue" { type = string }
variable "exports_bucket" { type = string }

variable "access_bindings" {
  type = object({
    ecs_cluster_arn         = string
    ecs_task_definition_arn = string
    ingest_ecs_role_arn     = string
    batch_ecs_role_arn      = string
    exports_prefix          = string
    reconciliation_key_arn  = string
    database_secret_arn     = string
  })

  validation {
    condition = var.access_bindings == null ? true : alltrue([
      can(regex("^arn:[a-z0-9-]+:ecs:[a-z0-9-]+:[0-9]{12}:cluster/[A-Za-z0-9_-]+$", var.access_bindings.ecs_cluster_arn)),
      can(regex("^arn:[a-z0-9-]+:ecs:[a-z0-9-]+:[0-9]{12}:task-definition/[A-Za-z0-9_-]+:[1-9][0-9]*$", var.access_bindings.ecs_task_definition_arn)),
      can(regex("^arn:[a-z0-9-]+:iam::[0-9]{12}:role/[A-Za-z0-9_+=,.@/-]+$", var.access_bindings.ingest_ecs_role_arn)),
      can(regex("^arn:[a-z0-9-]+:iam::[0-9]{12}:role/[A-Za-z0-9_+=,.@/-]+$", var.access_bindings.batch_ecs_role_arn)),
      var.access_bindings.ingest_ecs_role_arn != var.access_bindings.batch_ecs_role_arn,
      can(regex("^([A-Za-z0-9._-]+/)+$", var.access_bindings.exports_prefix)),
      can(regex("^arn:[a-z0-9-]+:kms:[a-z0-9-]+:[0-9]{12}:key/[a-f0-9-]+$", var.access_bindings.reconciliation_key_arn)),
      can(regex("^arn:[a-z0-9-]+:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+-[A-Za-z0-9]{6}$", var.access_bindings.database_secret_arn)),
    ])
    error_message = "Supply exact resource ARNs, distinct ECS roles, and a nonempty export prefix ending in a slash."
  }
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}
data "aws_region" "current" {}

locals {
  partition       = data.aws_partition.current.partition
  account_id      = data.aws_caller_identity.current.account_id
  region          = data.aws_region.current.region
  account_root    = "arn:${local.partition}:iam::${local.account_id}:root"
  github_issuer   = "token.actions.githubusercontent.com"
  workload_issuer = trimprefix(var.oidc_issuer, "https://")
  worker_arn      = "arn:${local.partition}:lambda:${local.region}:${local.account_id}:function:${var.worker_function}"
  exports_arn     = "arn:${local.partition}:s3:::${var.exports_bucket}"
  workloads = {
    reconcile = "system:serviceaccount:payments:reconciliation"
    batch     = "system:serviceaccount:payments:batch-export"
    export    = "system:serviceaccount:payments:audit-export"
    ingest    = "system:serviceaccount:payments:ledger-ingest"
    ledger    = "system:serviceaccount:payments:ledger-reader"
    reporting = "system:serviceaccount:payments:reporting"
  }
}

output "lambda_role_arn" { value = aws_iam_role.lambda.arn }
output "reporting_role_arn" { value = aws_iam_role.workload["reporting"].arn }
