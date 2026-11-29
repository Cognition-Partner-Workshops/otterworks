locals {
  name = var.run_token

  tags = {
    demo      = "legacy-portal-ec2"
    run_token = var.run_token
    RunToken  = var.run_token
    Expires   = var.expires
    ManagedBy = "terraform"
  }

  jar_key         = "legacy-portal.jar"
  artifact_bucket = "${local.name}-artifacts"
  log_group_name  = "/otterworks/legacy-portal-ec2/${var.run_token}/app"
  private_ec2     = var.private ? data.terraform_remote_state.portal[0].outputs.private_ec2 : null
  vpc_id          = var.private ? local.private_ec2.vpc_id : data.aws_vpc.this[0].id
}

data "aws_partition" "current" {}

data "aws_vpc" "this" {
  count = var.private ? 0 : 1
  tags  = { Name = var.vpc_name }
}

data "aws_subnets" "public" {
  count = var.private ? 0 : 1
  filter {
    name   = "vpc-id"
    values = [local.vpc_id]
  }

  filter {
    name   = "tag:Name"
    values = ["${var.public_subnet_name_prefix}*"]
  }
}

data "terraform_remote_state" "portal" {
  count   = var.private ? 1 : 0
  backend = "s3"
  config = {
    bucket = "otterworks-terraform-state"
    key    = "otterworks/legacy-portal-serverless/${var.serverless_run_token}/terraform.tfstate"
    region = "us-east-1"
  }

  lifecycle {
    precondition {
      condition     = can(regex("^lp-[0-9]{8}-[a-z0-9]{2}$", var.serverless_run_token))
      error_message = "Private mode requires the matching serverless run token."
    }
  }
}

# Amazon Linux 2023, x86_64.
data "aws_ssm_parameter" "al2023_ami" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

# The jar is built by lp-ec2-up (./mvnw -q -DskipTests package in
# services/legacy-portal) before Terraform runs, so the object below reads a
# file that already exists.
resource "aws_s3_bucket" "artifacts" {
  bucket        = local.artifact_bucket
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_object" "jar" {
  bucket = aws_s3_bucket.artifacts.id
  key    = local.jar_key
  source = "${path.module}/${var.jar_path}"
  etag   = filemd5("${path.module}/${var.jar_path}")
}

resource "aws_cloudwatch_log_group" "app" { # nosemgrep: terraform.aws.security.aws-cloudwatch-log-group-unencrypted.aws-cloudwatch-log-group-unencrypted
  name              = local.log_group_name
  retention_in_days = var.log_retention_days
}
