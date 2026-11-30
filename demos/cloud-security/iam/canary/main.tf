terraform {
  required_version = ">= 1.11.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

locals {
  release_probe_repositories = {
    audit-release-probe         = var.resource_names.release_images
    billing-release-probe       = var.resource_names.release_images
    catalog-release-probe       = var.resource_names.build_cache
    customer-sync-release-probe = var.resource_names.release_images
    fulfillment-release-probe   = var.resource_names.release_images
    identity-release-probe      = var.resource_names.build_cache
    media-release-probe         = var.resource_names.release_images
    reporting-release-probe     = var.resource_names.build_cache
    search-release-probe        = var.resource_names.release_images
  }

  release_probe_statements = {
    for job, repository in local.release_probe_repositories : job => [{
      Effect   = "Allow"
      Action   = ["ecr:DescribeImages", "ecr:DescribeRepositories", "ecr:ListImages"]
      Resource = ["arn:aws:ecr:${var.region}:${var.account_id}:repository/${var.name_prefix}/${repository}"]
    }]
  }

  canary_statements = merge(local.release_probe_statements, {
    billing-ingest-worker = [
      {
        Effect   = "Allow"
        Action   = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
        Resource = ["arn:aws:dynamodb:${var.region}:${var.account_id}:table/${var.name_prefix}-${var.resource_names.reconciliation}"]
      },
      {
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = ["arn:aws:ssm:${var.region}:${var.account_id}:parameter/${var.name_prefix}/${var.resource_names.configuration}"]
      }
    ]
  })
}

resource "aws_iam_role_policy" "canary" {
  for_each = local.canary_statements

  name = "${var.name_prefix}-workload"
  role = "${var.name_prefix}-${each.key}"
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = each.value
  })
}
