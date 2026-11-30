mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }

  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }

  mock_data "aws_region" {
    defaults = { region = "us-east-1" }
  }
}

variables {
  run_token         = "lp-20000101-xx"
  started_at        = "2000-01-01T00:00:00Z"
  worker_ami        = "ami-00000000000000000"
  worker_image_uri  = "000000000000.dkr.ecr.us-east-1.amazonaws.com/reconciliation:review"
  oidc_provider_arn = "arn:aws:iam::000000000000:oidc-provider/issuer.example.invalid"
  oidc_issuer       = "issuer.example.invalid"
  database_password = "mock-plan-input-not-a-credential"
}

run "network_is_private" {
  command = plan

  assert {
    condition     = module.network.database_is_public == false
    error_message = "The database must not be publicly accessible."
  }

  assert {
    condition     = length(module.network.database_subnet_ids) == 2
    error_message = "The database needs private subnets in two availability zones."
  }

  assert {
    condition     = module.network.service_paths.s3 == "vpc-gateway-endpoint" && module.network.service_paths.kms == "vpc-interface-endpoint"
    error_message = "S3 and KMS must be reached through VPC endpoints."
  }

  assert {
    condition     = module.network.flow_log_group_name == "/aws/vpc/lp-20000101-xx-payments/flow-logs"
    error_message = "VPC flow logs must be delivered to the module log group."
  }
}
