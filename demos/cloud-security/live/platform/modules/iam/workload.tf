resource "aws_iam_role" "workload" {
  for_each = local.workloads
  name     = "${var.name}-${each.key}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Action = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = var.oidc_provider_arn }
      Condition = {
        StringEquals = {
          "${local.workload_issuer}:aud" = "sts.amazonaws.com"
          "${local.workload_issuer}:sub" = each.value
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "reconciliation_exports" {
  count = var.access_bindings == null ? 0 : 1
  name  = "reconciliation-exports"
  role  = aws_iam_role.workload["reconcile"].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "ListExportPrefix"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = local.exports_arn
        Condition = { StringLike = { "s3:prefix" = "${var.access_bindings.exports_prefix}*" } }
      },
      {
        Sid      = "ReadWriteReconciliationObjects"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${local.exports_arn}/${var.access_bindings.exports_prefix}*"
      }
    ]
  })
}

resource "aws_iam_role_policy" "batch_key" {
  count = var.access_bindings == null ? 0 : 1
  name  = "batch-encryption-key"
  role  = aws_iam_role.workload["batch"].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
      Resource = var.access_bindings.reconciliation_key_arn
    }]
  })
}
