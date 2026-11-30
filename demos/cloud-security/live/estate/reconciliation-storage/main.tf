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
    key                  = "csec-20261130t/reconciliation-storage.tfstate"
    region               = "us-east-1"
    use_lockfile         = true
    workspace_key_prefix = "csec-20261130t/reconciliation-storage-workspaces"
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      run_token   = var.run_token
      Expires     = var.expires
      CsecFixture = "storage"
    }
  }
}

variable "account_id" {
  description = "Sandbox account the fixture may be applied to. Supplied at run time (TF_VAR_account_id), never committed."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be a 12-digit AWS account ID."
  }
}

variable "run_token" {
  description = "Run label shared by the verified IAM and network fixtures of this naming series."
  type        = string
  default     = "CSEC_20261130T"
}

variable "expires" {
  description = "RFC 3339 expiry; plan-check.sh requires it to be in the future and within 24 hours."
  type        = string

  validation {
    condition     = can(formatdate("YYYY", var.expires))
    error_message = "expires must be an RFC 3339 timestamp."
  }
}

variable "kms_enabled" {
  description = "false is the starting state (SSE-S3, unencrypted cache). true moves the export bucket to SSE-KMS and adds the encrypted cache copy."
  type        = bool
  default     = true
}

locals {
  prefix     = "lp-csec-20261130t-storage-recon-"
  bucket     = "${local.prefix}exports"
  bucket_arn = "arn:${data.aws_partition.current.partition}:s3:::${local.bucket}"
  account    = data.aws_caller_identity.current.account_id
  root       = "arn:${data.aws_partition.current.partition}:iam::${local.account}:root"

  # Key administration without any cryptographic or grant actions.
  key_admin_actions = [
    "kms:DescribeKey", "kms:GetKeyPolicy", "kms:GetKeyRotationStatus", "kms:ListResourceTags",
    "kms:ListKeyPolicies", "kms:ListGrants", "kms:ListAliases", "kms:PutKeyPolicy",
    "kms:EnableKeyRotation", "kms:DisableKeyRotation", "kms:RotateKeyOnDemand", "kms:ListKeyRotations",
    "kms:EnableKey", "kms:DisableKey", "kms:UpdateKeyDescription", "kms:CreateAlias", "kms:UpdateAlias",
    "kms:DeleteAlias", "kms:TagResource", "kms:UntagResource", "kms:RevokeGrant", "kms:RetireGrant",
    "kms:ScheduleKeyDeletion", "kms:CancelKeyDeletion",
  ]
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

# Export bucket

resource "aws_s3_bucket" "exports" {
  bucket        = local.bucket
  force_destroy = true
  tags          = { Name = local.bucket, DataClassification = "synthetic" }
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
        Resource  = [local.bucket_arn, "${local.bucket_arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      }],
      var.kms_enabled ? [
        {
          Sid       = "DenyNonKmsEncryptionHeader"
          Effect    = "Deny"
          Principal = "*"
          Action    = "s3:PutObject"
          Resource  = "${local.bucket_arn}/*"
          Condition = {
            Null            = { "s3:x-amz-server-side-encryption" = "false" }
            StringNotEquals = { "s3:x-amz-server-side-encryption" = "aws:kms" }
          }
        },
        {
          Sid       = "DenyOtherKmsKey"
          Effect    = "Deny"
          Principal = "*"
          Action    = "s3:PutObject"
          Resource  = "${local.bucket_arn}/*"
          Condition = {
            Null            = { "s3:x-amz-server-side-encryption-aws-kms-key-id" = "false" }
            StringNotEquals = { "s3:x-amz-server-side-encryption-aws-kms-key-id" = aws_kms_key.exports[0].arn }
          }
        },
      ] : []
    )
  })
}

resource "aws_kms_key" "exports" {
  count                   = var.kms_enabled ? 1 : 0
  description             = "${local.prefix}exports SSE-KMS key"
  enable_key_rotation     = true
  rotation_period_in_days = 365
  deletion_window_in_days = 7
  tags                    = { Name = "${local.prefix}exports" }
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "KeyAdministration"
        Effect    = "Allow"
        Principal = { AWS = local.root }
        Action    = local.key_admin_actions
        Resource  = "*"
      },
      {
        Sid       = "UseOnlyThroughS3ForExportsBucket"
        Effect    = "Allow"
        Principal = { AWS = local.root }
        Action    = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*"]
        Resource  = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService"                   = "s3.us-east-1.amazonaws.com"
            "kms:CallerAccount"                = local.account
            "kms:EncryptionContext:aws:s3:arn" = local.bucket_arn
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

# Detached scratch volume standing in for the worker cache

resource "aws_kms_key" "cache" {
  count                   = var.kms_enabled ? 1 : 0
  description             = "${local.prefix}cache EBS key"
  enable_key_rotation     = true
  rotation_period_in_days = 365
  deletion_window_in_days = 7
  tags                    = { Name = "${local.prefix}cache" }
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "KeyAdministration"
        Effect    = "Allow"
        Principal = { AWS = local.root }
        Action    = local.key_admin_actions
        Resource  = "*"
      },
      {
        Sid       = "UseOnlyThroughEC2"
        Effect    = "Allow"
        Principal = { AWS = local.root }
        Action    = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*"]
        Resource  = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService"    = "ec2.us-east-1.amazonaws.com"
            "kms:CallerAccount" = local.account
          }
        }
      },
      {
        Sid       = "GrantsOnlyForEC2Resources"
        Effect    = "Allow"
        Principal = { AWS = local.root }
        Action    = "kms:CreateGrant"
        Resource  = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService"    = "ec2.us-east-1.amazonaws.com"
            "kms:CallerAccount" = local.account
          }
          Bool = { "kms:GrantIsForAWSResource" = "true" }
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
  volume_id   = aws_ebs_volume.scratch.id
  description = "${local.prefix}scratch source"
  tags        = { Name = "${local.prefix}scratch-source" }
}

resource "aws_ebs_snapshot_copy" "scratch_encrypted" {
  count              = var.kms_enabled ? 1 : 0
  source_snapshot_id = aws_ebs_snapshot.scratch.id
  source_region      = "us-east-1"
  description        = "${local.prefix}scratch encrypted copy"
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

output "export_key_arn" {
  value = var.kms_enabled ? aws_kms_key.exports[0].arn : null
}
