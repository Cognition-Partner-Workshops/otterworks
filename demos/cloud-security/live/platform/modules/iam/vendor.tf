resource "aws_iam_role" "legacy_vendor" {
  name = "${var.name}-reconciliation-vendor"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Action = "sts:AssumeRole"
      Principal = { AWS = "arn:aws:iam::000000000000:root" }
    }]
  })
}
