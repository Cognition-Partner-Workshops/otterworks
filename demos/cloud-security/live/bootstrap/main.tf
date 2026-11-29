terraform {
  required_version = ">= 1.11.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.0"
    }
  }

  backend "s3" {
    bucket               = "otterworks-terraform-state"
    key                  = "csec-20261129l/bootstrap.tfstate"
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
  account = "599083837640"
  prefix  = "csec-20261129l"
  host    = "partner-workshops.devinenterprise.com"
  org     = "org-81cfbfadc2fe4630a4fd30ab46054c50"
  roles = {
    cloud-guard-readonly = "service_user_id:service-user-b31d2004431d4bc9b8d712670dad39b1"
    engineer             = "requesting_user_id:user-3b791b93c4a24872b21083b234f9c2db"
  }
  state_bucket = "arn:aws:s3:::otterworks-terraform-state"
  ecr_repo     = "arn:aws:ecr:us-east-1:${local.account}:repository/${local.prefix}/*"
}

data "tls_certificate" "issuer" {
  url = "https://${local.host}"
}

resource "aws_iam_openid_connect_provider" "devin" {
  url             = data.tls_certificate.issuer.url
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = [data.tls_certificate.issuer.certificates[0].sha1_fingerprint]
  tags            = { Name = "${local.prefix}-oidc" }
}

resource "aws_iam_role" "worker" {
  for_each             = local.roles
  name                 = "${local.prefix}-${each.key}"
  max_session_duration = 14400
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = aws_iam_openid_connect_provider.devin.arn }
      Condition = {
        StringEquals = {
          "${local.host}:aud" = "sts.amazonaws.com"
          "${local.host}:sub" = "org_id:${local.org}:${each.value}"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "audit" {
  for_each   = aws_iam_role.worker
  role       = each.value.name
  policy_arn = "arn:aws:iam::aws:policy/SecurityAudit"
}

resource "aws_iam_role_policy" "read" {
  for_each = aws_iam_role.worker
  name     = "evidence-read"
  role     = each.value.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["cloudtrail:LookupEvents", "tag:GetResources", "sts:GetCallerIdentity"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["ecr:DescribeImageScanFindings", "ecr:DescribeImages"]
        Resource = local.ecr_repo
      }
    ]
  })
}

resource "aws_iam_role_policy" "engineer" {
  name = "run-controls"
  role = aws_iam_role.worker["engineer"].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["ecr:GetAuthorizationToken", "ec2:DescribeAvailabilityZones", "ec2:DescribeSecurityGroupRules"]
        Resource = "*"
      },
      {
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload",
          "ecr:GetDownloadUrlForLayer", "ecr:InitiateLayerUpload", "ecr:PutImage",
          "ecr:StartImageScan", "ecr:UploadLayerPart"
        ]
        Resource = local.ecr_repo
      },
      {
        Effect = "Allow"
        Action = [
          "ec2:AuthorizeSecurityGroupIngress", "ec2:RevokeSecurityGroupIngress",
          "ec2:ModifySecurityGroupRules", "ec2:CreateTags", "ec2:DeleteTags"
        ]
        Resource  = "arn:aws:ec2:us-east-1:${local.account}:security-group/*"
        Condition = { StringEquals = { "aws:ResourceTag/run_token" = "CSEC_20261129L", "ec2:ResourceTag/Name" = "${local.prefix}-ingest" } }
      },
      {
        Effect    = "Allow"
        Action    = "ec2:CreateTags"
        Resource  = "arn:aws:ec2:us-east-1:${local.account}:security-group-rule/*"
        Condition = { StringEquals = { "ec2:CreateAction" = "AuthorizeSecurityGroupIngress" } }
      },
      {
        Effect   = "Allow"
        Action   = ["iam:CreatePolicyVersion", "iam:DeletePolicyVersion", "iam:SetDefaultPolicyVersion", "iam:Get*", "iam:List*"]
        Resource = "arn:aws:iam::${local.account}:policy/otterworks-${local.prefix}-synthetic-staging"
      },
      {
        Effect   = "Allow"
        Action   = ["iam:Get*", "iam:List*"]
        Resource = "arn:aws:iam::${local.account}:role/otterworks-${local.prefix}-staging-*"
      },
      {
        Effect   = "Allow"
        Action   = "rds-data:*"
        Resource = "arn:aws:rds:us-east-1:${local.account}:cluster:${local.prefix}-postgres"
      },
      {
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = "arn:aws:secretsmanager:us-east-1:${local.account}:secret:${local.prefix}/*"
      },
      {
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = local.state_bucket
        Condition = { StringLike = { "s3:prefix" = "${local.prefix}/*" } }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = "${local.state_bucket}/${local.prefix}/*"
      },
      {
        Effect   = "Deny"
        Action   = "s3:*"
        Resource = "${local.state_bucket}/${local.prefix}/bootstrap.tfstate*"
      },
      {
        Effect   = "Deny"
        Action   = "sts:AssumeRole"
        Resource = "*"
      },
      {
        Effect = "Deny"
        Action = "iam:*"
        Resource = concat([aws_iam_openid_connect_provider.devin.arn], [
          for role in aws_iam_role.worker : role.arn
        ])
      }
    ]
  })
}

output "oidc_provider_arn" {
  value = aws_iam_openid_connect_provider.devin.arn
}

output "roles" {
  value = {
    for name, role in aws_iam_role.worker : name => {
      arn   = role.arn
      trust = jsondecode(role.assume_role_policy)
    }
  }
}
