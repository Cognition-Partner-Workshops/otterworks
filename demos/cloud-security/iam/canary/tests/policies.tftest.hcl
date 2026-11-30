mock_provider "aws" {}

variables {
  account_id  = join("", [for i in range(12) : "0"])
  region      = "us-east-1"
  name_prefix = "example"
  resource_names = {
    build_cache    = "build-cache"
    release_images = "release-images"
    reconciliation = "reconciliation"
    configuration  = "configuration"
  }
}

run "plans_only_the_measured_canary_scope" {
  command = plan

  assert {
    condition = toset(keys(aws_iam_role_policy.canary)) == toset([
      "audit-release-probe",
      "billing-ingest-worker",
      "billing-release-probe",
      "catalog-release-probe",
      "customer-sync-release-probe",
      "fulfillment-release-probe",
      "identity-release-probe",
      "media-release-probe",
      "reporting-release-probe",
      "search-release-probe",
    ])
    error_message = "Only the ten canary workload policies should be managed."
  }

  assert {
    condition = alltrue([
      for job, policy in aws_iam_role_policy.canary :
      policy.name == "example-workload" && policy.role == "example-${job}"
    ])
    error_message = "Each policy must target the existing fixture role and inline policy name."
  }

  assert {
    condition = alltrue([
      for job, policy in aws_iam_role_policy.canary : jsondecode(policy.policy) == jsondecode(jsonencode({
        Version = "2012-10-17"
        Statement = [{
          Effect = "Allow"
          Action = ["ecr:DescribeImages", "ecr:DescribeRepositories", "ecr:ListImages"]
          Resource = [
            "arn:aws:ecr:${var.region}:${var.account_id}:repository/example/${contains(["catalog-release-probe", "identity-release-probe", "reporting-release-probe"], job) ? "build-cache" : "release-images"}"
          ]
        }]
      })) if job != "billing-ingest-worker"
    ])
    error_message = "Each release probe must allow only the three observed ECR reads on its specific repository."
  }

  assert {
    condition = jsondecode(aws_iam_role_policy.canary["billing-ingest-worker"].policy) == jsondecode(jsonencode({
      Version = "2012-10-17"
      Statement = [
        {
          Effect   = "Allow"
          Action   = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
          Resource = ["arn:aws:dynamodb:${var.region}:${var.account_id}:table/example-reconciliation"]
        },
        {
          Effect   = "Allow"
          Action   = ["ssm:GetParameter"]
          Resource = ["arn:aws:ssm:${var.region}:${var.account_id}:parameter/example/configuration"]
        }
      ]
    }))
    error_message = "Billing ingestion must allow only the observed DynamoDB and SSM reads on their specific targets."
  }
}
