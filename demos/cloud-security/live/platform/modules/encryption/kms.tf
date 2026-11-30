data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}
data "aws_region" "current" {}

locals {
  account_id       = data.aws_caller_identity.current.account_id
  account_root     = "arn:${data.aws_partition.current.partition}:iam::${local.account_id}:root"
  region           = data.aws_region.current.region
  dns_suffix       = data.aws_partition.current.dns_suffix
  regional_arn     = "arn:${data.aws_partition.current.partition}"
  worker_log_arn   = "${local.regional_arn}:logs:${local.region}:${local.account_id}:log-group:${local.worker_log_group}"
  queue_name       = "${var.name}-reconciliation"
  queue_arn        = "${local.regional_arn}:sqs:${local.region}:${local.account_id}:${local.queue_name}"
  topic_name       = "${var.name}-events"
  topic_arn        = "${local.regional_arn}:sns:${local.region}:${local.account_id}:${local.topic_name}"
  storage_services = ["ec2.${local.region}.${local.dns_suffix}", "rds.${local.region}.${local.dns_suffix}"]
  batch_role_arn   = "${local.regional_arn}:iam::${local.account_id}:role/${var.batch_role_name}"
}

resource "aws_kms_key" "operations" {
  description         = "Reconciliation operations key"
  enable_key_rotation = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AccountAdministration"
        Effect    = "Allow"
        Principal = { AWS = local.account_root }
        Action = [
          "kms:CancelKeyDeletion", "kms:DescribeKey", "kms:DisableKey", "kms:DisableKeyRotation",
          "kms:EnableKey", "kms:EnableKeyRotation", "kms:GetKeyPolicy", "kms:GetKeyRotationStatus",
          "kms:ListKeyPolicies", "kms:ListResourceTags", "kms:PutKeyPolicy", "kms:ScheduleKeyDeletion",
          "kms:TagResource", "kms:UntagResource", "kms:UpdateKeyDescription"
        ]
        Resource = "*"
      },
      {
        Sid       = "BatchExport"
        Effect    = "Allow"
        Principal = { AWS = local.account_root }
        Action    = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource  = "*"
        Condition = {
          ArnEquals = { "aws:PrincipalArn" = local.batch_role_arn }
        }
      },
      {
        Sid       = "StorageServiceUse"
        Effect    = "Allow"
        Principal = { AWS = local.account_root }
        Action    = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey", "kms:GenerateDataKeyWithoutPlaintext", "kms:ReEncryptFrom", "kms:ReEncryptTo"]
        Resource  = "*"
        Condition = {
          StringEquals = { "kms:ViaService" = local.storage_services }
        }
      },
      {
        Sid       = "StorageServiceGrants"
        Effect    = "Allow"
        Principal = { AWS = local.account_root }
        Action    = "kms:CreateGrant"
        Resource  = "*"
        Condition = {
          StringEquals = { "kms:ViaService" = local.storage_services }
          Bool         = { "kms:GrantIsForAWSResource" = "true" }
        }
      },
      {
        Sid       = "QueueUse"
        Effect    = "Allow"
        Principal = { AWS = local.account_root }
        Action    = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource  = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService"                    = "sqs.${local.region}.${local.dns_suffix}"
            "kms:EncryptionContext:aws:sqs:arn" = local.queue_arn
          }
        }
      },
      {
        Sid       = "TopicUse"
        Effect    = "Allow"
        Principal = { AWS = local.account_root }
        Action    = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource  = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService"                         = "sns.${local.region}.${local.dns_suffix}"
            "kms:EncryptionContext:aws:sns:topicArn" = local.topic_arn
          }
        }
      },
      {
        Sid       = "TopicService"
        Effect    = "Allow"
        Principal = { Service = "sns.${local.dns_suffix}" }
        Action    = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource  = "*"
        Condition = {
          StringEquals = { "kms:EncryptionContext:aws:sns:topicArn" = local.topic_arn }
        }
      },
      {
        Sid       = "WorkerLogs"
        Effect    = "Allow"
        Principal = { Service = "logs.${local.region}.${local.dns_suffix}" }
        Action    = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:Describe*"]
        Resource  = "*"
        Condition = {
          ArnEquals = { "kms:EncryptionContext:aws:logs:arn" = local.worker_log_arn }
        }
      }
    ]
  })
}

output "operations_key_arn" {
  value = aws_kms_key.operations.arn
}
