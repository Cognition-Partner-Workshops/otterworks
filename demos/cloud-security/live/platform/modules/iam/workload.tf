resource "aws_iam_role" "workload" {
  for_each = local.workloads
  name     = "${var.name}-${each.key}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = var.oidc_provider_arn }
      Condition = {
        StringEquals = {
          "${local.oidc_condition_key}:sub" = "system:${each.value}"
          "${local.oidc_condition_key}:aud" = "sts.amazonaws.com"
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
        Sid       = "ListExportPrefix"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = local.exports_bucket_arn
        Condition = { StringLike = { "s3:prefix" = "${var.access.exports_prefix}*" } }
      },
      {
        Sid      = "ReadWriteExportObjects"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${local.exports_bucket_arn}/${var.access.exports_prefix}*"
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
      Effect   = "Allow"
      Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
      Resource = var.access.batch_key_arn
    }]
  })
}
