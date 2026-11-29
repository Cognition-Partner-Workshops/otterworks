locals {
  name = var.run_token

  tags = {
    demo      = "legacy-portal-serverless"
    run_token = var.run_token
    RunToken  = var.run_token
    Expires   = var.expires
    ManagedBy = "terraform"
  }

  function_names = { for ctx, _ in var.contexts : ctx => "${local.name}-${ctx}" }
}

data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

data "aws_vpc" "this" {
  count = var.private ? 0 : 1
  tags  = { Name = var.vpc_name }
}

data "aws_subnets" "private" {
  count = var.private ? 0 : 1
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.this[0].id]
  }

  filter {
    name   = "tag:Name"
    values = ["${var.private_subnet_name_prefix}*"]
  }
}
