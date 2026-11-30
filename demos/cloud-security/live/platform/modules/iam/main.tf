variable "name" { type = string }
variable "oidc_provider_arn" { type = string }
variable "oidc_issuer" { type = string }

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  account_root = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:root"
  workloads = {
    reconcile = "serviceaccount:payments:reconciliation"
    batch     = "serviceaccount:payments:batch-export"
    export    = "serviceaccount:payments:audit-export"
    ingest    = "serviceaccount:payments:ledger-ingest"
    ledger    = "serviceaccount:payments:ledger-reader"
    reporting = "serviceaccount:payments:reporting"
  }
}

output "lambda_role_arn" {
  value      = aws_iam_role.lambda.arn
  depends_on = [aws_iam_role_policy.lambda_vpc]
}
