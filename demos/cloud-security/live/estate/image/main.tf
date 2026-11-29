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
    key                  = "csec-20261129l/image.tfstate"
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

resource "aws_ecr_repository" "document_service" {
  name                 = "csec-20261129l/document-service"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

output "repository" {
  value = {
    arn = aws_ecr_repository.document_service.arn
    url = aws_ecr_repository.document_service.repository_url
  }
}
