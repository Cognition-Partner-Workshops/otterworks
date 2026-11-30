terraform {
  required_version = ">= 1.9.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "account_id" {
  type = string
}

variable "run_token" {
  type = string
  validation {
    condition     = can(regex("^lp-[0-9]{8}-[a-z]{2}$", var.run_token))
    error_message = "Use a unique, run-scoped lp-YYYYMMDD-xx token."
  }
}

variable "started_at" {
  type = string
}

variable "availability_zone" {
  type = string
}

locals {
  tags = {
    run_token = var.run_token
    Expires   = timeadd(var.started_at, "4h")
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = local.tags
  }
}

resource "aws_s3_bucket" "reconciliation_exports" {
  bucket = "${var.run_token}-reconciliation-exports"
  tags   = { DataClassification = "restricted-template" }
}

resource "aws_s3_bucket_public_access_block" "reconciliation_exports" {
  bucket                  = aws_s3_bucket.reconciliation_exports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_ebs_volume" "reconciliation_cache" {
  availability_zone = var.availability_zone
  size              = 1
  type              = "gp3"
  encrypted         = false
  tags              = { Name = "${var.run_token}-reconciliation-cache" }
}

output "export_bucket" {
  value = aws_s3_bucket.reconciliation_exports.id
}

output "cache_volume" {
  value = aws_ebs_volume.reconciliation_cache.id
}
