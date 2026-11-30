mock_provider "aws" {}

variables {
  account_id         = join("", [for i in range(12) : "0"])
  region             = "us-east-1"
  role_name_prefix   = "synthetic-"
  inline_policy_name = "synthetic-policy"
  resource_names = {
    build_cache    = "example/build-cache"
    release_images = "example/release-images"
    reconciliation = "example-reconciliation"
    work_queue     = "example-work-queue"
    configuration  = "/example/configuration"
    rollout        = "/example/rollout"
    billing_export = "/example/billing-export"
  }
}

run "scope_stays_on_the_settled_roles" {
  command = plan

  assert {
    condition = length(aws_iam_role_policy.workload) == 36 && length(setintersection(
      toset(keys(aws_iam_role_policy.workload)),
      toset(["billing-ingest-worker", "billing-release-probe", "search-release-probe", "identity-release-probe",
        "media-release-probe", "fulfillment-release-probe", "catalog-release-probe", "audit-release-probe",
        "reporting-release-probe", "customer-sync-release-probe", "search-batch-reconcile",
      "catalog-index-refresh", "customer-sync-ingest-worker", "billing-export-worker"])
    )) == 0
    error_message = "The module must include exactly 36 settled roles and exclude all canary and held policies."
  }

  assert {
    condition     = aws_iam_role_policy.workload["billing-index-refresh"].role == "synthetic-billing-index-refresh" && aws_iam_role_policy.workload["billing-index-refresh"].name == "synthetic-policy"
    error_message = "Policy updates must target the existing role and inline policy names."
  }

  assert {
    condition = toset([
      for statement in jsondecode(aws_iam_role_policy.workload["billing-index-refresh"].policy).Statement :
      "${one(statement.Action)}|${split(":", one(statement.Resource))[5]}"
      ]) == toset([
      "dynamodb:DescribeTimeToLive|table/example-reconciliation",
      "ecr:DescribeImages|repository/example/release-images",
      "ssm:GetParameters|parameter/example/configuration",
    ])
    error_message = "The fixture's action/resource pairs must stay bound to the intended resources."
  }
}

run "rollback_preserves_addresses_and_restores_the_baseline" {
  command = plan

  variables {
    restore_baseline = true
  }

  assert {
    condition     = length(aws_iam_role_policy.workload) == 36 && length(distinct([for role in aws_iam_role_policy.workload : role.policy])) == 1
    error_message = "Rollback must set the prior policy at each existing address."
  }

  assert {
    condition     = sum([for statement in jsondecode(aws_iam_role_policy.workload["billing-index-refresh"].policy).Statement : length(statement.Action) * length(statement.Resource)]) == 21
    error_message = "Rollback must restore the prior 21 action/resource pairs."
  }
}
