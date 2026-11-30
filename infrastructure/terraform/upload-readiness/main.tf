data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

data "aws_partition" "current" {}

data "aws_eks_cluster" "this" {
  name = "otterworks-dev"
}

data "aws_iam_openid_connect_provider" "eks" {
  url = data.aws_eks_cluster.this.identity[0].oidc[0].issuer
}

data "terraform_remote_state" "otterworks" {
  backend = "s3"

  config = {
    bucket = "otterworks-terraform-state"
    key    = "otterworks/terraform.tfstate"
    region = "us-east-1"
  }
}

locals {
  oidc_host         = trimprefix(data.aws_eks_cluster.this.identity[0].oidc[0].issuer, "https://")
  function_name     = "${var.run_token}-readiness"
  max_receive_count = 5
  shared            = data.terraform_remote_state.otterworks.outputs
  metadata_table    = local.shared.dynamodb_file_metadata_table
  dynamodb_arn      = "arn:${data.aws_partition.current.partition}:dynamodb:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:table"
  file_table_arns = [
    "${local.dynamodb_arn}/${local.metadata_table}",
    "${local.dynamodb_arn}/${local.shared.dynamodb_folders_table}",
    "${local.dynamodb_arn}/${local.shared.dynamodb_file_versions_table}",
    "${local.dynamodb_arn}/${local.shared.dynamodb_file_shares_table}",
  ]
}
