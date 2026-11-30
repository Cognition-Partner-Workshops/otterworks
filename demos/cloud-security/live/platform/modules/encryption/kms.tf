data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}
data "aws_region" "current" {}

resource "aws_kms_key" "operations" {
  description             = "Reconciliation exports and scratch storage key"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid = "AccountAdministration", Effect = "Allow", Action = "kms:*", Resource = "*"
        Principal = {
          AWS = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:root"
        }
      },
      {
        Sid       = "DenyDirectCryptoOutsideStorageServices"
        Effect    = "Deny"
        Principal = { AWS = "*" }
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:ReEncrypt*",
          "kms:GenerateDataKey*"
        ]
        Resource = "*"
        Condition = {
          Bool = {
            "aws:PrincipalIsAWSService" = "false"
          }
          StringNotEquals = {
            "kms:ViaService" = [
              "s3.${data.aws_region.current.region}.amazonaws.com",
              "ec2.${data.aws_region.current.region}.amazonaws.com"
            ]
          }
        }
      }
    ]
  })
}
