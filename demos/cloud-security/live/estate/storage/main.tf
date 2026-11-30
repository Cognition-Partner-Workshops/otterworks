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
    key                  = "csec-20261130t/storage.tfstate"
    region               = "us-east-1"
    use_lockfile         = true
    workspace_key_prefix = "csec-20261130t/workspaces"
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["599083837640"]

  default_tags {
    tags = {
      run_token   = "CSEC_20261130T"
      Expires     = var.expires
      CsecFixture = "storage"
    }
  }
}

variable "expires" {
  type    = string
  default = "2026-12-01T05:00:00Z"
}

variable "kms_enabled" {
  description = "false keeps the starting SSE-S3 state; true moves the export bucket to SSE-KMS and adds the encrypted cache copy."
  type        = bool
  default     = true
}

locals {
  prefix = "lp-csec-20261130t-storage-"
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "exports" {
  bucket        = "${local.prefix}exports"
  force_destroy = true
}

resource "aws_s3_bucket_ownership_controls" "exports" {
  bucket = aws_s3_bucket.exports.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "exports" {
  bucket                  = aws_s3_bucket.exports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "exports" {
  bucket = aws_s3_bucket.exports.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = var.kms_enabled ? "aws:kms" : "AES256"
      kms_master_key_id = var.kms_enabled ? aws_kms_key.exports[0].arn : null
    }
    bucket_key_enabled = var.kms_enabled
  }
}

resource "aws_kms_key" "exports" {
  count                   = var.kms_enabled ? 1 : 0
  description             = "${local.prefix}exports SSE-KMS key"
  enable_key_rotation     = true
  deletion_window_in_days = 7
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "KeyAdministrationOnly"
        Effect    = "Allow"
        Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
        Action = [
          "kms:Create*", "kms:Describe*", "kms:Enable*", "kms:List*", "kms:Put*", "kms:Update*",
          "kms:Revoke*", "kms:Disable*", "kms:Get*", "kms:Delete*", "kms:TagResource",
          "kms:UntagResource", "kms:ScheduleKeyDeletion", "kms:CancelKeyDeletion",
        ]
        Resource = "*"
      },
      {
        Sid       = "UseOnlyThroughS3ForExportsBucket"
        Effect    = "Allow"
        Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
        Action    = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:DescribeKey"]
        Resource  = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService"                   = "s3.us-east-1.amazonaws.com"
            "kms:CallerAccount"                = data.aws_caller_identity.current.account_id
            "kms:EncryptionContext:aws:s3:arn" = "arn:aws:s3:::${local.prefix}exports"
          }
        }
      },
    ]
  })
}

resource "aws_kms_alias" "exports" {
  count         = var.kms_enabled ? 1 : 0
  name          = "alias/${local.prefix}exports"
  target_key_id = aws_kms_key.exports[0].key_id
}

resource "aws_s3_bucket_policy" "exports" {
  bucket     = aws_s3_bucket.exports.id
  depends_on = [aws_s3_bucket_public_access_block.exports]
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [{
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.exports.arn, "${aws_s3_bucket.exports.arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      }],
      var.kms_enabled ? [{
        Sid       = "DenyWritesWithoutExportsKey"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:PutObject"
        Resource  = "${aws_s3_bucket.exports.arn}/*"
        Condition = {
          StringNotEqualsIfExists = {
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = aws_kms_key.exports[0].arn
          }
        }
      }] : []
    )
  })
}

resource "aws_kms_key" "cache" {
  count                   = var.kms_enabled ? 1 : 0
  description             = "${local.prefix}cache EBS key"
  enable_key_rotation     = true
  deletion_window_in_days = 7
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "KeyAdministrationOnly"
        Effect    = "Allow"
        Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
        Action = [
          "kms:Create*", "kms:Describe*", "kms:Enable*", "kms:List*", "kms:Put*", "kms:Update*",
          "kms:Revoke*", "kms:Disable*", "kms:Get*", "kms:Delete*", "kms:TagResource",
          "kms:UntagResource", "kms:ScheduleKeyDeletion", "kms:CancelKeyDeletion",
        ]
        Resource = "*"
      },
      {
        Sid       = "UseOnlyThroughEC2"
        Effect    = "Allow"
        Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
        Action    = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:DescribeKey", "kms:CreateGrant"]
        Resource  = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService"    = "ec2.us-east-1.amazonaws.com"
            "kms:CallerAccount" = data.aws_caller_identity.current.account_id
          }
        }
      },
    ]
  })
}

resource "aws_kms_alias" "cache" {
  count         = var.kms_enabled ? 1 : 0
  name          = "alias/${local.prefix}cache"
  target_key_id = aws_kms_key.cache[0].key_id
}

resource "aws_ebs_volume" "scratch" {
  availability_zone = "us-east-1a"
  size              = 1
  type              = "gp3"
  encrypted         = false
  tags              = { Name = "${local.prefix}scratch" }
}

resource "aws_ebs_snapshot" "scratch" {
  volume_id = aws_ebs_volume.scratch.id
  tags      = { Name = "${local.prefix}scratch-source" }
}

resource "aws_ebs_snapshot_copy" "scratch_encrypted" {
  count              = var.kms_enabled ? 1 : 0
  source_snapshot_id = aws_ebs_snapshot.scratch.id
  source_region      = "us-east-1"
  encrypted          = true
  kms_key_id         = aws_kms_key.cache[0].arn
  tags               = { Name = "${local.prefix}scratch-encrypted" }
}

resource "aws_ebs_volume" "scratch_encrypted" {
  count             = var.kms_enabled ? 1 : 0
  availability_zone = "us-east-1a"
  type              = "gp3"
  snapshot_id       = aws_ebs_snapshot_copy.scratch_encrypted[0].id
  encrypted         = true
  kms_key_id        = aws_kms_key.cache[0].arn
  tags              = { Name = "${local.prefix}scratch-encrypted" }
}

output "export_bucket" {
  value = aws_s3_bucket.exports.id
}
