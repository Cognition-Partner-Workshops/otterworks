data "aws_region" "current" {}
data "aws_partition" "current" {}
data "aws_caller_identity" "current" {}

locals {
  region     = data.aws_region.current.region
  partition  = data.aws_partition.current.partition
  account_id = data.aws_caller_identity.current.account_id

  exports_bucket_arn = "arn:${local.partition}:s3:::${var.name}-reconciliation-exports"

  # Endpoints the worker, operations host and export worker need without an Internet path.
  interface_endpoints = {
    ssm            = { policy = false }
    ssmmessages    = { policy = false }
    ec2messages    = { policy = false }
    kms            = { policy = true }
    logs           = { policy = true }
    secretsmanager = { policy = true }
    sqs            = { policy = true }
  }

  account_only_endpoint_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AccountPrincipalsOnly"
      Effect    = "Allow"
      Principal = "*"
      Action    = "*"
      Resource  = "*"
      Condition = {
        StringEquals = { "aws:PrincipalAccount" = local.account_id }
      }
    }]
  })
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.reconciliation.id
  service_name      = "com.amazonaws.${local.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.app.id]

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "ReconciliationExports"
        Effect    = "Allow"
        Principal = "*"
        Action    = ["s3:ListBucket", "s3:GetObject", "s3:PutObject"]
        Resource  = [local.exports_bucket_arn, "${local.exports_bucket_arn}/reconciliation/*"]
        Condition = {
          StringEquals = { "aws:PrincipalAccount" = local.account_id }
        }
      },
      {
        Sid       = "ManagedAgentAndPackageBuckets"
        Effect    = "Allow"
        Principal = "*"
        Action    = "s3:GetObject"
        Resource = [
          "arn:${local.partition}:s3:::aws-ssm-${local.region}/*",
          "arn:${local.partition}:s3:::amazon-ssm-${local.region}/*",
          "arn:${local.partition}:s3:::amazon-ssm-packages-${local.region}/*",
          "arn:${local.partition}:s3:::${local.region}-birdwatcher-prod/*",
          "arn:${local.partition}:s3:::aws-ssm-document-attachments-${local.region}/*",
          "arn:${local.partition}:s3:::patch-baseline-snapshot-${local.region}/*",
          "arn:${local.partition}:s3:::al2023-repos-${local.region}-*/*",
        ]
      }
    ]
  })

  tags = { Name = "${var.name}-s3" }
}

resource "aws_vpc_endpoint" "interface" {
  for_each            = local.interface_endpoints
  vpc_id              = aws_vpc.reconciliation.id
  service_name        = "com.amazonaws.${local.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = [for subnet in aws_subnet.app : subnet.id]
  security_group_ids  = [aws_security_group.endpoints.id]
  policy              = each.value.policy ? local.account_only_endpoint_policy : null

  tags = { Name = "${var.name}-${each.key}" }
}

output "service_paths" {
  value = {
    s3  = "vpc-gateway-endpoint"
    kms = "vpc-interface-endpoint"
  }
}
