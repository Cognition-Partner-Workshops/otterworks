variable "name" { type = string }
variable "oidc_provider_arn" { type = string }
variable "oidc_issuer" { type = string }

variable "ci_oidc_provider_arn" {
  type        = string
  default     = null
  description = "CI OIDC provider ARN. Defaults to the account's GitHub Actions provider."
}

variable "ci_oidc_subjects" {
  type        = list(string)
  default     = ["repo:Cognition-Partner-Workshops/otterworks:environment:production"]
  description = "CI token subjects allowed to assume the deploy role."
}

variable "break_glass_principal_arns" {
  type        = list(string)
  default     = []
  description = "Principals allowed to request break-glass sessions with MFA. Defaults to the account."
}

variable "worker_image_repository" {
  type        = string
  default     = "reconciliation"
  description = "ECR repository holding the export worker image."
}

variable "passed_role_services" {
  type = map(string)
  default = {
    export = "lambda.amazonaws.com"
    ingest = "ecs-tasks.amazonaws.com"
    batch  = "ecs-tasks.amazonaws.com"
  }
  description = "Workload roles CI may pass, mapped to the only service each may be passed to."

  validation {
    condition     = alltrue([for role in keys(var.passed_role_services) : contains(["export", "ingest", "batch"], role)])
    error_message = "CI may pass only the export, ingest and batch roles."
  }
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}
data "aws_region" "current" {}

locals {
  partition    = data.aws_partition.current.partition
  account_id   = data.aws_caller_identity.current.account_id
  region       = data.aws_region.current.region
  account_root = "arn:${local.partition}:iam::${local.account_id}:root"
  arn_prefix   = "${local.partition}:%s:${local.region}:${local.account_id}"
  oidc_issuer  = trimprefix(var.oidc_issuer, "https://")

  ci_oidc_provider_arn = coalesce(
    var.ci_oidc_provider_arn,
    "arn:${local.partition}:iam::${local.account_id}:oidc-provider/token.actions.githubusercontent.com"
  )

  export_worker_function_arn = "arn:${format(local.arn_prefix, "lambda")}:function:${var.name}-export-worker"
  export_worker_log_group    = "arn:${format(local.arn_prefix, "logs")}:log-group:/aws/lambda/${var.name}-export-worker"
  reconciliation_queue_arn   = "arn:${format(local.arn_prefix, "sqs")}:${var.name}-reconciliation"
  database_secret_arn        = "arn:${format(local.arn_prefix, "secretsmanager")}:secret:${var.name}/database-??????"
  reconciliation_key_alias   = "alias/${var.name}-reconciliation"
  account_keys_arn           = "arn:${format(local.arn_prefix, "kms")}:key/*"
  exports_bucket_arn         = "arn:${local.partition}:s3:::${var.name}-reconciliation-exports"
  reconciliation_prefix      = "reconciliation/"
  reconciliation_family      = "${var.name}-reconciliation"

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
output "deploy_role_arn" { value = aws_iam_role.deploy.arn }
output "break_glass_role_arn" { value = aws_iam_role.break_glass.arn }
output "workload_role_arns" { value = { for key, role in aws_iam_role.workload : key => role.arn } }
