mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111111111111" }
  }

  mock_data "aws_eks_cluster" {
    defaults = {
      arn      = "arn:aws:eks:us-east-1:111111111111:cluster/otterworks-dev"
      identity = [{ oidc = [{ issuer = "https://oidc.eks.us-east-1.amazonaws.com/id/EXAMPLE" }] }]
    }
  }

  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }

  mock_resource "aws_dynamodb_table" {
    defaults = { arn = "arn:aws:dynamodb:us-east-1:111111111111:table/otterworks-demo-control" }
  }

  mock_resource "aws_kms_key" {
    defaults = {
      arn    = "arn:aws:kms:us-east-1:111111111111:key/12345678-1234-1234-1234-123456789abc"
      key_id = "12345678-1234-1234-1234-123456789abc"
    }
  }
}

variables {
  enable_dns                 = false
  enable_github_actions_role = false
}

run "dashboard_can_only_maintain_shared_app_role_trust" {
  # Apply to the mock provider only, so the account ID is known.
  command = apply

  assert {
    condition = [
      for statement in data.aws_iam_policy_document.dashboard.statement : statement.sid
      if anytrue([
        for action in statement.actions :
        startswith(lower(action), "iam:") || strcontains(action, "*") || strcontains(action, "?")
      ])
    ] == ["TenantIrsaTrust"]
    error_message = "The dashboard must not receive IAM actions outside the tenant trust statement."
  }

  assert {
    condition = alltrue([
      for statement in data.aws_iam_policy_document.dashboard.statement :
      statement.effect == "Allow" &&
      toset(statement.actions) == toset(["iam:GetRole", "iam:UpdateAssumeRolePolicy"]) &&
      toset(statement.resources) == toset([
        "arn:aws:iam::111111111111:role/otterworks-admin-service-dev",
        "arn:aws:iam::111111111111:role/otterworks-analytics-service-dev",
        "arn:aws:iam::111111111111:role/otterworks-api-gateway-dev",
        "arn:aws:iam::111111111111:role/otterworks-audit-service-dev",
        "arn:aws:iam::111111111111:role/otterworks-auth-service-dev",
        "arn:aws:iam::111111111111:role/otterworks-collab-service-dev",
        "arn:aws:iam::111111111111:role/otterworks-document-service-dev",
        "arn:aws:iam::111111111111:role/otterworks-file-service-dev",
        "arn:aws:iam::111111111111:role/otterworks-notification-service-dev",
        "arn:aws:iam::111111111111:role/otterworks-search-service-dev",
      ])
      if statement.sid == "TenantIrsaTrust"
    ])
    error_message = "GetRole and UpdateAssumeRolePolicy must be scoped to exactly the shared dev app roles."
  }
}
