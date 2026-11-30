mock_provider "aws" {
  mock_data "aws_partition" {
    defaults = { partition = "aws", dns_suffix = "amazonaws.com" }
  }

  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

override_data {
  target = data.terraform_remote_state.portal[0]
  values = {
    outputs = {
      private_ec2 = {
        vpc_id     = "vpc-0123456789abcdef0"
        vpc_cidr   = "10.0.0.0/16"
        subnet_ids = ["subnet-0123456789abcdef0", "subnet-0123456789abcdef1"]
        db_host    = "portal.example.test"
        db_secret  = "arn:aws:secretsmanager:us-east-1:000000000000:secret:mock"
        db_name    = "legacyportal"
      }
    }
  }
}

variables {
  run_token            = "lp-ec2-20261005-tf"
  private              = true
  serverless_run_token = "lp-20261005-tf"
  jar_path             = "files/user_data.sh"
}

run "private_builder_policy_default" {
  command = plan

  assert {
    condition     = length(data.aws_iam_role.builder) == 1 && length(aws_iam_role_policy_attachment.ssm_tunnel) == 1 && aws_iam_role_policy_attachment.ssm_tunnel[0].role == data.aws_iam_role.builder[0].name
    error_message = "By default a private run should look up the builder role and attach its tunnel policy at ssm_tunnel[0]."
  }
}

run "private_builder_policy_disabled" {
  command = plan

  variables {
    attach_builder_policy = false
  }

  assert {
    condition     = length(data.aws_iam_role.builder) == 0 && length(aws_iam_role_policy_attachment.ssm_tunnel) == 0
    error_message = "Disabling the builder policy must skip both the shared role lookup and its attachment."
  }
}
