terraform {
  required_version = ">= 1.7"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

locals {
  resources = {
    repository_build_cache    = "arn:${var.partition}:ecr:${var.region}:${var.account_id}:repository/${var.resource_names.build_cache}"
    repository_release_images = "arn:${var.partition}:ecr:${var.region}:${var.account_id}:repository/${var.resource_names.release_images}"
    table_reconciliation      = "arn:${var.partition}:dynamodb:${var.region}:${var.account_id}:table/${var.resource_names.reconciliation}"
    table_work_queue          = "arn:${var.partition}:dynamodb:${var.region}:${var.account_id}:table/${var.resource_names.work_queue}"
    parameter_configuration   = "arn:${var.partition}:ssm:${var.region}:${var.account_id}:parameter${var.resource_names.configuration}"
    parameter_rollout         = "arn:${var.partition}:ssm:${var.region}:${var.account_id}:parameter${var.resource_names.rollout}"
    parameter_billing_export  = "arn:${var.partition}:ssm:${var.region}:${var.account_id}:parameter${var.resource_names.billing_export}"
  }

  approved_workloads = {
    billing-index-refresh = {
      table_reconciliation      = ["dynamodb:DescribeTimeToLive"]
      repository_release_images = ["ecr:DescribeImages"]
      parameter_configuration   = ["ssm:GetParameters"]
    }
    billing-runtime-health = {
      repository_build_cache  = ["ecr:DescribeRepositories"]
      parameter_configuration = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    billing-batch-reconcile = {
      table_reconciliation      = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      repository_release_images = ["ecr:ListImages"]
      parameter_rollout         = ["ssm:GetParameter"]
    }
    search-ingest-worker = {
      table_work_queue        = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    search-index-refresh = {
      table_reconciliation      = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      repository_release_images = ["ecr:DescribeImages"]
      parameter_configuration   = ["ssm:GetParameters"]
    }
    search-runtime-health = {
      repository_release_images = ["ecr:DescribeRepositories", "ecr:ListImages"]
      parameter_rollout         = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    identity-ingest-worker = {
      table_reconciliation    = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    identity-index-refresh = {
      table_work_queue       = ["dynamodb:DescribeTimeToLive"]
      repository_build_cache = ["ecr:DescribeImages", "ecr:ListImages"]
      parameter_rollout      = ["ssm:GetParameters"]
    }
    identity-runtime-health = {
      repository_release_images = ["ecr:DescribeRepositories"]
      parameter_configuration   = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    identity-batch-reconcile = {
      table_reconciliation    = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    media-ingest-worker = {
      table_reconciliation      = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
      repository_release_images = ["ecr:ListImages"]
      parameter_rollout         = ["ssm:GetParameter"]
    }
    media-index-refresh = {
      table_reconciliation      = ["dynamodb:DescribeTimeToLive"]
      repository_release_images = ["ecr:DescribeImages"]
      parameter_configuration   = ["ssm:GetParameters"]
    }
    media-runtime-health = {
      repository_build_cache  = ["ecr:DescribeRepositories"]
      parameter_configuration = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    media-batch-reconcile = {
      table_reconciliation    = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    fulfillment-ingest-worker = {
      table_work_queue        = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    fulfillment-index-refresh = {
      table_reconciliation      = ["dynamodb:DescribeTimeToLive"]
      repository_release_images = ["ecr:DescribeImages"]
      parameter_configuration   = ["ssm:GetParameters"]
    }
    fulfillment-runtime-health = {
      repository_release_images = ["ecr:DescribeRepositories"]
      parameter_configuration   = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    fulfillment-batch-reconcile = {
      table_work_queue       = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      repository_build_cache = ["ecr:ListImages"]
      parameter_rollout      = ["ssm:GetParameter"]
    }
    catalog-ingest-worker = {
      table_reconciliation    = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    catalog-runtime-health = {
      table_reconciliation      = ["dynamodb:DescribeTable"]
      repository_release_images = ["ecr:DescribeRepositories", "ecr:ListImages"]
      parameter_rollout         = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    catalog-batch-reconcile = {
      table_reconciliation    = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    notifications-ingest-worker = {
      table_reconciliation    = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    notifications-index-refresh = {
      table_reconciliation      = ["dynamodb:DescribeTimeToLive"]
      repository_release_images = ["ecr:DescribeImages", "ecr:ListImages"]
      parameter_rollout         = ["ssm:GetParameters"]
    }
    notifications-runtime-health = {
      repository_build_cache  = ["ecr:DescribeRepositories"]
      parameter_configuration = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    notifications-batch-reconcile = {
      table_reconciliation    = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    notifications-release-probe = {
      table_reconciliation      = ["dynamodb:DescribeTable"]
      repository_release_images = ["ecr:DescribeImages", "ecr:DescribeRepositories", "ecr:ListImages"]
    }
    audit-ingest-worker = {
      table_work_queue       = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
      repository_build_cache = ["ecr:ListImages"]
      parameter_rollout      = ["ssm:GetParameter"]
    }
    audit-runtime-health = {
      repository_release_images = ["ecr:DescribeRepositories"]
      parameter_configuration   = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    audit-batch-reconcile = {
      table_work_queue        = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    reporting-ingest-worker = {
      table_reconciliation    = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource"]
      parameter_configuration = ["ssm:GetParameter"]
    }
    reporting-index-refresh = {
      table_work_queue        = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      repository_build_cache  = ["ecr:DescribeImages"]
      parameter_configuration = ["ssm:GetParameters"]
    }
    reporting-runtime-health = {
      repository_release_images = ["ecr:DescribeRepositories"]
      parameter_configuration   = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    reporting-batch-reconcile = {
      table_reconciliation      = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      repository_release_images = ["ecr:ListImages"]
      parameter_rollout         = ["ssm:GetParameter"]
    }
    customer-sync-index-refresh = {
      table_reconciliation      = ["dynamodb:DescribeTimeToLive"]
      repository_release_images = ["ecr:DescribeImages"]
      parameter_configuration   = ["ssm:GetParameters"]
    }
    customer-sync-runtime-health = {
      repository_build_cache = ["ecr:DescribeRepositories", "ecr:ListImages"]
      parameter_rollout      = ["ssm:GetParameter", "ssm:GetParameters"]
    }
    customer-sync-batch-reconcile = {
      table_reconciliation    = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive"]
      parameter_configuration = ["ssm:GetParameter"]
    }
  }

  baseline = [
    {
      Action   = ["ecr:DescribeRepositories", "ecr:ListImages", "ecr:DescribeImages"]
      Resource = [local.resources.repository_build_cache, local.resources.repository_release_images]
    },
    {
      Action   = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive", "dynamodb:ListTagsOfResource"]
      Resource = [local.resources.table_reconciliation, local.resources.table_work_queue]
    },
    {
      Action   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParameterHistory"]
      Resource = [local.resources.parameter_billing_export, local.resources.parameter_configuration, local.resources.parameter_rollout]
    },
  ]

  baseline_policy = {
    Version   = "2012-10-17"
    Statement = [for statement in local.baseline : merge(statement, { Effect = "Allow" })]
  }

  workload_policies = {
    for service, scope in local.approved_workloads : service => {
      Version = "2012-10-17"
      Statement = [for resource, actions in scope : {
        Effect   = "Allow"
        Action   = actions
        Resource = [local.resources[resource]]
      }]
    }
  }

  selected_policies = {
    for service, candidate in local.workload_policies :
    service => var.restore_baseline ? jsonencode(local.baseline_policy) : jsonencode(candidate)
  }
}

resource "aws_iam_role_policy" "workload" {
  for_each = local.selected_policies

  name   = var.inline_policy_name
  role   = "${var.role_name_prefix}${each.key}"
  policy = each.value

  lifecycle {
    prevent_destroy = true
  }
}
