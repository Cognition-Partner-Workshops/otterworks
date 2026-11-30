resource "aws_iam_role" "workload" {
  for_each = local.workloads
  name     = "${var.name}-${each.key}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "ServiceAccountWebIdentity"
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = var.oidc_provider_arn }
      Condition = {
        StringEquals = {
          "${local.oidc_issuer}:sub" = "system:${each.value}"
          "${local.oidc_issuer}:aud" = "sts.amazonaws.com"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "reconciliation_exports" {
  name = "reconciliation-exports"
  role = aws_iam_role.workload["reconcile"].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListReconciliationPrefix"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = local.exports_bucket_arn
        Condition = {
          StringLike = { "s3:prefix" = [local.reconciliation_prefix, "${local.reconciliation_prefix}*"] }
        }
      },
      {
        Sid      = "ReadWriteReconciliationObjects"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${local.exports_bucket_arn}/${local.reconciliation_prefix}*"
      },
      {
        Sid      = "ReconciliationKeyThroughS3"
        Effect   = "Allow"
        Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource = local.account_keys_arn
        Condition = {
          "ForAnyValue:StringEquals" = { "kms:ResourceAliases" = local.reconciliation_key_alias }
          StringEquals               = { "kms:ViaService" = "s3.${local.region}.amazonaws.com" }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "batch_key" {
  name = "batch-encryption-key"
  role = aws_iam_role.workload["batch"].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "ReconciliationKeyBatchExport"
      Effect   = "Allow"
      Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
      Resource = local.account_keys_arn
      Condition = {
        "ForAnyValue:StringEquals" = { "kms:ResourceAliases" = local.reconciliation_key_alias }
      }
    }]
  })
}
