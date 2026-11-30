data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}
data "aws_region" "current" {}

locals {
  partition     = data.aws_partition.current.partition
  account_id    = data.aws_caller_identity.current.account_id
  region        = data.aws_region.current.region
  account_root  = "arn:${local.partition}:iam::${local.account_id}:root"
  workload_role = "arn:${local.partition}:iam::${local.account_id}:role/${var.name}"

  key_administration = {
    Sid       = "AccountKeyAdministration"
    Effect    = "Allow"
    Principal = { AWS = local.account_root }
    Resource  = "*"
    Action = [
      "kms:CancelKeyDeletion", "kms:DescribeKey", "kms:DisableKey", "kms:DisableKeyRotation",
      "kms:EnableKey", "kms:EnableKeyRotation", "kms:GetKeyPolicy", "kms:GetKeyRotationStatus",
      "kms:ListGrants", "kms:ListResourceTags", "kms:PutKeyPolicy", "kms:RevokeGrant",
      "kms:ScheduleKeyDeletion", "kms:TagResource", "kms:UntagResource", "kms:UpdateKeyDescription"
    ]
  }

  bucket_keys = {
    exports = {
      bucket = aws_s3_bucket.exports.bucket
      role   = "${local.workload_role}-reconcile"
    }
    audit = {
      bucket = aws_s3_bucket.audit.bucket
      role   = "arn:${local.partition}:iam::${local.account_id}:root"
    }
  }

  volume_key_services = { ledger = "rds", cache = "ec2" }
  export_log_arn      = "arn:${local.partition}:logs:${local.region}:${local.account_id}:log-group:/aws/lambda/${var.name}-export-worker"
}

resource "aws_kms_key" "operations" {
  description         = "Reconciliation operations key"
  enable_key_rotation = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      local.key_administration,
      {
        Sid       = "BatchExport"
        Effect    = "Allow"
        Principal = { AWS = "${local.workload_role}-batch" }
        Action    = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource  = "*"
      }
    ]
  })
}

resource "aws_kms_key" "bucket" {
  for_each            = local.bucket_keys
  description         = "${var.name} ${each.key} bucket key"
  enable_key_rotation = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      local.key_administration,
      {
        Sid       = "BucketEncryptionViaS3"
        Effect    = "Allow"
        Principal = { AWS = each.value.role }
        Action    = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource  = "*"
        Condition = {
          StringEquals = { "kms:ViaService" = "s3.${local.region}.${data.aws_partition.current.dns_suffix}" }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = [
              "arn:${local.partition}:s3:::${each.value.bucket}",
              "arn:${local.partition}:s3:::${each.value.bucket}/*"
            ]
          }
        }
      }
    ]
  })
}

resource "aws_kms_key" "volume" {
  for_each            = local.volume_key_services
  description         = "${var.name} ${each.key} storage key"
  enable_key_rotation = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      local.key_administration,
      {
        Sid       = "StorageServiceCryptography"
        Effect    = "Allow"
        Principal = { AWS = local.account_root }
        Action    = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey*", "kms:ReEncrypt*"]
        Resource  = "*"
        Condition = {
          StringEquals = { "kms:ViaService" = "${each.value}.${local.region}.${data.aws_partition.current.dns_suffix}" }
        }
      },
      {
        Sid       = "StorageServiceGrants"
        Effect    = "Allow"
        Principal = { AWS = local.account_root }
        Action    = "kms:CreateGrant"
        Resource  = "*"
        Condition = {
          StringEquals = { "kms:ViaService" = "${each.value}.${local.region}.${data.aws_partition.current.dns_suffix}" }
          Bool         = { "kms:GrantIsForAWSResource" = "true" }
        }
      }
    ]
  })
}

resource "aws_kms_key" "export_logs" {
  description         = "${var.name} export worker logs key"
  enable_key_rotation = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      local.key_administration,
      {
        Sid       = "ExportLogGroupEncryption"
        Effect    = "Allow"
        Principal = { Service = "logs.${local.region}.${data.aws_partition.current.dns_suffix}" }
        Action    = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:DescribeKey"]
        Resource  = "*"
        Condition = {
          ArnEquals = { "kms:EncryptionContext:aws:logs:arn" = local.export_log_arn }
        }
      }
    ]
  })
}
