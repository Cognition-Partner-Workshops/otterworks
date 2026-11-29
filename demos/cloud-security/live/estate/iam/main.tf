terraform {
  required_version = ">= 1.11.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  backend "s3" {
    bucket               = "otterworks-terraform-state"
    key                  = "csec-20261129l/iam.tfstate"
    region               = "us-east-1"
    use_lockfile         = true
    workspace_key_prefix = "csec-20261129l/workspaces"
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["599083837640"]

  default_tags {
    tags = {
      run_token = "CSEC_20261129L"
      Expires   = "2026-12-02T17:00:00Z"
    }
  }
}

locals {
  seed_plan = jsondecode(file("${path.module}/../../../iam/offline.tfplan.json"))
  policy    = one(local.seed_plan.resource_changes).change.after.policy
}

resource "aws_iam_policy" "staging" {
  name   = "otterworks-csec-20261129l-synthetic-staging"
  policy = local.policy
}

resource "aws_iam_role" "staging" {
  name = "otterworks-csec-20261129l-staging-sample"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { AWS = "arn:aws:iam::599083837640:role/csec-20261129l-engineer" }
    }]
  })
}

resource "aws_iam_role_policy" "staging_guardrail" {
  name = "synthetic-boundary"
  role = aws_iam_role.staging.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Deny"
        NotAction = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource  = "*"
      },
      {
        Effect      = "Deny"
        Action      = "s3:*"
        NotResource = "arn:aws:s3:::synthetic-control-bucket/staging/sample.json"
      },
      {
        Effect    = "Deny"
        Action    = "s3:*"
        Resource  = "*"
        Condition = { StringNotEquals = { "aws:ResourceAccount" = "599083837640" } }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "staging" {
  role       = aws_iam_role.staging.name
  policy_arn = aws_iam_policy.staging.arn
}

output "staging" {
  value = {
    role_arn   = aws_iam_role.staging.arn
    policy_arn = aws_iam_policy.staging.arn
  }
}
