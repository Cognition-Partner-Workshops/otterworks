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

run "production_topology_plans" {
  command = plan

  assert {
    condition     = module.encryption.exports_kms_rotation_enabled == true
    error_message = "Reconciliation KMS key must enable automatic rotation."
  }

  assert {
    condition     = module.encryption.exports_kms_policy_restricts_direct_crypto == true
    error_message = "Reconciliation KMS key policy must restrict direct cryptographic use and forbid wildcard allow."
  }

  assert {
    condition     = module.encryption.exports_sse_algorithm == "aws:kms" && module.encryption.exports_bucket_key_enabled == true
    error_message = "Reconciliation exports bucket must use SSE-KMS with S3 Bucket Key enabled."
  }

  assert {
    condition     = module.encryption.worker_cache_encrypted == true
    error_message = "Reconciliation scratch cache volume must be encrypted."
  }
}
