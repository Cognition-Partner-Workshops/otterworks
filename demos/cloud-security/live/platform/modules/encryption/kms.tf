data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

resource "aws_kms_key" "operations" {
  description         = "Reconciliation operations key"
  enable_key_rotation = false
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
        Sid       = "BroadOperations", Effect = "Allow", Action = "kms:*", Resource = "*"
        Principal = { AWS = "*" }
      }
    ]
  })
}
