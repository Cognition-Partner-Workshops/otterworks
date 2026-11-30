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
  name              = "lp-20000101-xx-payments"
  oidc_provider_arn = "arn:aws:iam::000000000000:oidc-provider/issuer.example.invalid"
  oidc_issuer       = "issuer.example.invalid"
}

run "iam_least_privilege" {
  command = plan

  module {
    source = "../../modules/iam"
  }

  assert {
    condition = alltrue([
      for statement in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      !contains(flatten([statement.Action]), "*") && !contains(flatten([statement.Resource]), "*")
    ])
    error_message = "Deploy policy must not grant wildcard actions or resources."
  }

  assert {
    condition = length([
      for statement in jsondecode(aws_iam_role_policy.deploy.policy).Statement : statement
      if contains(flatten([statement.Action]), "iam:PassRole") && can(statement.Condition.StringEquals["iam:PassedToService"])
    ]) == 3
    error_message = "Deploy role passes exactly the export, ingest and batch roles, each to one service."
  }

  assert {
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Action == "sts:AssumeRoleWithWebIdentity"
    error_message = "Deploy role must be assumed through CI web identity, not the account root."
  }

  assert {
    condition = (
      aws_iam_role.break_glass.max_session_duration <= 3600 &&
      jsondecode(aws_iam_role.break_glass.assume_role_policy).Statement[0].Condition.Bool["aws:MultiFactorAuthPresent"] == "true"
    )
    error_message = "Break-glass sessions must be MFA-backed and at most one hour."
  }

  assert {
    condition = alltrue([
      for key, role in aws_iam_role.workload :
      jsondecode(role.assume_role_policy).Statement[0].Action == "sts:AssumeRoleWithWebIdentity" &&
      jsondecode(role.assume_role_policy).Statement[0].Principal.Federated == var.oidc_provider_arn &&
      jsondecode(role.assume_role_policy).Statement[0].Condition.StringEquals["issuer.example.invalid:sub"] == "system:${local.workloads[key]}" &&
      jsondecode(role.assume_role_policy).Statement[0].Condition.StringEquals["issuer.example.invalid:aud"] == "sts.amazonaws.com"
    ])
    error_message = "Each workload role trusts only its own service account with the STS audience check."
  }

  assert {
    condition = (
      jsondecode(aws_iam_role_policy.reconciliation_exports.policy).Statement[1].Resource ==
      "arn:aws:s3:::lp-20000101-xx-payments-reconciliation-exports/reconciliation/*"
    )
    error_message = "Reconciliation object access stays inside the reconciliation/ prefix."
  }

  assert {
    condition = (
      toset(jsondecode(aws_iam_role_policy.batch_key.policy).Statement[0].Action) == toset(["kms:Decrypt", "kms:GenerateDataKey"]) &&
      jsondecode(aws_iam_role_policy.batch_key.policy).Statement[0].Condition["ForAnyValue:StringEquals"]["kms:ResourceAliases"] == "alias/lp-20000101-xx-payments-reconciliation"
    )
    error_message = "Batch role uses only Decrypt and GenerateDataKey on the reconciliation key."
  }

  assert {
    condition = alltrue([
      for statement in jsondecode(aws_iam_role_policy.lambda.policy).Statement :
      !contains(flatten([statement.Action]), "*") && !contains(flatten([statement.Resource]), "*")
    ])
    error_message = "Export worker policy must stay scoped to its secret, queue, key and logs."
  }
}
