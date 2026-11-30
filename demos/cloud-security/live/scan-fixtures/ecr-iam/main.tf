terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["000000000000"]
}

variable "image_refresh_project_name" {
  description = "Name of the CodeBuild project allowed to assume the image refresh role."
  type        = string
  default     = "security-scan-fixture-image-refresh"
}

variable "image_puller_role_arns" {
  description = "ARNs of the IAM roles allowed to pull images from the repository."
  type        = list(string)

  validation {
    condition     = length(var.image_puller_role_arns) > 0 && alltrue([for arn in var.image_puller_role_arns : can(regex("^arn:aws[a-z-]*:iam::[0-9]{12}:role/.+$", arn))])
    error_message = "image_puller_role_arns must list at least one IAM role ARN."
  }
}

data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

data "aws_region" "current" {}

locals {
  image_refresh_project_arn = "arn:${data.aws_partition.current.partition}:codebuild:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:project/${var.image_refresh_project_name}"

  ecr_pull_actions = [
    "ecr:BatchGetImage",
    "ecr:GetDownloadUrlForLayer",
  ]

  ecr_push_actions = [
    "ecr:BatchCheckLayerAvailability",
    "ecr:InitiateLayerUpload",
    "ecr:UploadLayerPart",
    "ecr:CompleteLayerUpload",
    "ecr:PutImage",
  ]
}

resource "aws_ecr_repository" "image" {
  name                 = "security-scan-fixture/image"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_repository_policy" "publish" {
  repository = aws_ecr_repository.image.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "ImageRefreshPublisher"
        Effect    = "Allow"
        Principal = { AWS = aws_iam_role.image_refresh.arn }
        Action    = local.ecr_push_actions
      },
      {
        Sid       = "ImagePullers"
        Effect    = "Allow"
        Principal = { AWS = var.image_puller_role_arns }
        Action    = local.ecr_pull_actions
      }
    ]
  })
}

resource "aws_iam_role" "image_refresh" {
  name = "security-scan-fixture-image-refresh"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "BuildService"
      Effect    = "Allow"
      Principal = { Service = "codebuild.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = data.aws_caller_identity.current.account_id
        }
        ArnEquals = {
          "aws:SourceArn" = local.image_refresh_project_arn
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "image_refresh" {
  name = "publish"
  role = aws_iam_role.image_refresh.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "RegistryLogin"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Sid      = "PublishImage"
        Effect   = "Allow"
        Action   = concat(local.ecr_push_actions, local.ecr_pull_actions)
        Resource = aws_ecr_repository.image.arn
      }
    ]
  })
}
