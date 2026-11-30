variable "name" { type = string }
variable "oidc_provider_arn" { type = string }
variable "oidc_issuer" { type = string }

variable "access" {
  description = "Approved CI identity and ECS targets, destination service for each passable role, export prefix, and reconciliation KMS key."
  type = object({
    deploy_oidc_provider_arn               = string
    deploy_oidc_subject                    = string
    reconciliation_ecs_cluster_arn         = string
    reconciliation_ecs_task_definition_arn = string
    pass_role_services = object({
      export = string
      ingest = string
      batch  = string
    })
    exports_prefix = string
    batch_key_arn  = string
  })

  validation {
    condition = (
      can(regex("^arn:[a-z0-9-]+:iam::[0-9]{12}:oidc-provider/[^/*?$\\s][^*?$\\s]*$", var.access.deploy_oidc_provider_arn)) &&
      trimspace(var.access.deploy_oidc_subject) == var.access.deploy_oidc_subject &&
      var.access.deploy_oidc_subject != "" &&
      can(regex("^arn:[a-z0-9-]+:ecs:[a-z0-9-]+:[0-9]{12}:cluster/[a-zA-Z0-9_-]+$", var.access.reconciliation_ecs_cluster_arn)) &&
      can(regex("^arn:[a-z0-9-]+:ecs:[a-z0-9-]+:[0-9]{12}:task-definition/[a-zA-Z0-9_-]+:[0-9]+$", var.access.reconciliation_ecs_task_definition_arn)) &&
      alltrue([for service in values(var.access.pass_role_services) : can(regex("^[a-z0-9-]+\\.amazonaws\\.com(\\.cn)?$", service))]) &&
      can(regex("^[^*?$]+/$", var.access.exports_prefix)) &&
      can(regex("^arn:[a-z0-9-]+:kms:[a-z0-9-]+:[0-9]{12}:key/[a-zA-Z0-9-]+$", var.access.batch_key_arn))
    )
    error_message = "Provide the CI OIDC provider ARN and exact subject, ECS cluster and revisioned task definition ARNs, AWS service principals, a literal nonempty export prefix ending in /, and a KMS key ARN."
  }
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}
data "aws_region" "current" {}

locals {
  partition                 = data.aws_partition.current.partition
  region                    = data.aws_region.current.region
  account_id                = data.aws_caller_identity.current.account_id
  account_root              = "arn:${local.partition}:iam::${local.account_id}:root"
  oidc_condition_key        = trimsuffix(trimprefix(var.oidc_issuer, "https://"), "/")
  deploy_oidc_condition_key = split(":oidc-provider/", var.access.deploy_oidc_provider_arn)[1]
  export_worker_name        = "${var.name}-export-worker"
  exports_bucket_arn        = "arn:${local.partition}:s3:::${var.name}-reconciliation-exports"
  workloads = {
    reconcile = "serviceaccount:payments:reconciliation"
    batch     = "serviceaccount:payments:batch-export"
    export    = "serviceaccount:payments:audit-export"
    ingest    = "serviceaccount:payments:ledger-ingest"
    ledger    = "serviceaccount:payments:ledger-reader"
    reporting = "serviceaccount:payments:reporting"
  }
}

output "lambda_role_arn" { value = aws_iam_role.lambda.arn }
