# KAN-256 trace evidence: an IRSA role for document-service in the
# otterworks-kan256-x* preview namespaces that keeps the shared role's
# permissions (S3 files bucket, SNS events topic) and adds X-Ray writes for the ADOT sidecar. Run-token owned;
# destroy with `terraform destroy` once the traces are captured.
terraform {
  required_version = ">= 1.7.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.40"
    }
  }
  backend "s3" {
    bucket = "otterworks-terraform-state"
    key    = "otterworks/kan256-xray/lp-20261130-k256x.tfstate"
    region = "us-east-1"
  }
}

variable "run_token" {
  type    = string
  default = "lp-20261130-k256x"
}

variable "expires" {
  type    = string
  default = "2026-12-03T20:00:00Z"
}

provider "aws" {
  region = "us-east-1"
  default_tags {
    tags = {
      run_token = var.run_token
      Expires   = var.expires
    }
  }
}

data "aws_eks_cluster" "this" {
  name = "otterworks-dev"
}

data "aws_iam_openid_connect_provider" "eks" {
  url = data.aws_eks_cluster.this.identity[0].oidc[0].issuer
}

data "aws_caller_identity" "current" {}

locals {
  oidc_host = trimprefix(data.aws_eks_cluster.this.identity[0].oidc[0].issuer, "https://")
}

resource "aws_iam_role" "document_service" {
  name = "${var.run_token}-document-service"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = data.aws_iam_openid_connect_provider.eks.arn }
      Condition = {
        StringEquals = { "${local.oidc_host}:aud" = "sts.amazonaws.com" }
        StringLike   = { "${local.oidc_host}:sub" = "system:serviceaccount:otterworks-kan256-x*:document-service" }
      }
    }]
  })
}

resource "aws_iam_role_policy" "shared_copy" {
  name = "shared-document-service"
  role = aws_iam_role.document_service.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = ["arn:aws:s3:::otterworks-files-dev", "arn:aws:s3:::otterworks-files-dev/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["sns:Publish"]
        Resource = ["arn:aws:sns:us-east-1:${data.aws_caller_identity.current.account_id}:otterworks-events-dev"]
      },
    ]
  })
}

resource "aws_iam_role_policy" "xray" {
  name = "xray-write"
  role = aws_iam_role.document_service.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"]
      Resource = "*"
    }]
  })
}

output "role_arn" {
  value = aws_iam_role.document_service.arn
}
