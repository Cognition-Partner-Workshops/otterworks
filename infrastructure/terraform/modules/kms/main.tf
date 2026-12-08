# ------------------------------------------------------------------------------
# OtterWorks KMS Module
# Customer managed key for app-layer data at rest: DynamoDB, SNS, Secrets
# Manager, ElastiCache and CloudWatch Logs.
# ------------------------------------------------------------------------------

locals {
  common_tags = {
    Module  = "kms"
    Project = var.project
  }

  # Services that may use the key on behalf of an account principal that is
  # already allowed to call them. Same access model as the AWS managed keys
  # these resources used before, so no IRSA role needs a KMS grant of its own.
  via_services = [for s in ["dynamodb", "sns", "secretsmanager", "elasticache"] : "${s}.${var.aws_region}.amazonaws.com"]
}

data "aws_iam_policy_document" "key" {
  statement {
    sid       = "AccountAdministration"
    actions   = ["kms:*"]
    resources = ["*"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.account_id}:root"]
    }
  }

  statement {
    sid = "AccountUseThroughAppServices"
    actions = [
      "kms:Encrypt",
      "kms:Decrypt",
      "kms:ReEncrypt*",
      "kms:GenerateDataKey*",
      "kms:CreateGrant",
      "kms:DescribeKey",
    ]
    resources = ["*"]

    principals {
      type        = "AWS"
      identifiers = ["*"]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:CallerAccount"
      values   = [var.account_id]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = local.via_services
    }
  }

  statement {
    sid = "CloudWatchLogs"
    actions = [
      "kms:Encrypt*",
      "kms:Decrypt*",
      "kms:ReEncrypt*",
      "kms:GenerateDataKey*",
      "kms:Describe*",
    ]
    resources = ["*"]

    principals {
      type        = "Service"
      identifiers = ["logs.${var.aws_region}.amazonaws.com"]
    }

    condition {
      test     = "ArnLike"
      variable = "kms:EncryptionContext:aws:logs:arn"
      values   = ["arn:aws:logs:${var.aws_region}:${var.account_id}:log-group:*"]
    }
  }
}

resource "aws_kms_key" "app" {
  description             = "OtterWorks ${var.environment} app-layer data at rest"
  enable_key_rotation     = true
  deletion_window_in_days = var.environment == "dev" ? 7 : 30
  policy                  = data.aws_iam_policy_document.key.json

  tags = merge(local.common_tags, {
    Service = "shared-encryption"
  })
}

resource "aws_kms_alias" "app" {
  name          = "alias/${var.project}-app-${var.environment}"
  target_key_id = aws_kms_key.app.key_id
}
