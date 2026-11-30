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

run "encryption_controls" {
  command = plan

  module {
    source = "../../modules/encryption"
  }

  variables {
    name                       = "lp-20000101-xx-payments"
    worker_instance_id         = "i-00000000000000000"
    cache_availability_zone    = "us-east-1a"
    database_subnet_ids        = ["subnet-00000000000000000"]
    database_is_public         = true
    database_security_group_id = "sg-00000000000000000"
    lambda_role_arn            = "arn:aws:iam::000000000000:role/mock"
  }

  assert {
    condition     = aws_kms_key.reconciliation.enable_key_rotation
    error_message = "Reconciliation key rotation must be enabled."
  }

  assert {
    condition = alltrue([
      for statement in jsondecode(aws_kms_key.reconciliation.policy).Statement :
      !(statement.Effect == "Allow" && try(statement.Principal.AWS, "") == "*")
    ])
    error_message = "The key policy must not allow Principal \"*\"."
  }

  assert {
    condition     = aws_kms_alias.reconciliation.name == "alias/lp-20000101-xx-payments-reconciliation"
    error_message = "The reconciliation key alias must follow the naming contract."
  }

  assert {
    condition     = aws_ebs_volume.worker_cache.encrypted && aws_ebs_volume.worker_cache.availability_zone == "us-east-1a"
    error_message = "The worker cache volume must be encrypted in us-east-1a."
  }

  assert {
    condition     = aws_db_instance.reconciliation.storage_encrypted && !aws_db_instance.reconciliation.publicly_accessible
    error_message = "The ledger must be encrypted and private even when database_is_public is true."
  }

  assert {
    condition     = one(aws_db_parameter_group.reconciliation.parameter).value == "1"
    error_message = "rds.force_ssl must be 1."
  }

  assert {
    condition = (
      !contains(keys(aws_lambda_function.export_worker.environment[0].variables), "DB_PASSWORD") &&
      contains(keys(aws_lambda_function.export_worker.environment[0].variables), "DB_SECRET_ARN")
    )
    error_message = "The export worker must receive DB_SECRET_ARN instead of DB_PASSWORD."
  }

  assert {
    condition     = aws_secretsmanager_secret.database.name == "lp-20000101-xx-payments/database"
    error_message = "The database secret must follow the naming contract."
  }

  assert {
    condition = (
      aws_cloudwatch_log_group.export_worker.name == "/aws/lambda/lp-20000101-xx-payments-export-worker" &&
      aws_cloudwatch_log_group.export_worker.retention_in_days == 365
    )
    error_message = "The export worker log group must be retained."
  }

  assert {
    condition = alltrue([
      for config in aws_s3_bucket_server_side_encryption_configuration.this :
      one(config.rule).bucket_key_enabled && one(one(config.rule).apply_server_side_encryption_by_default).sse_algorithm == "aws:kms"
    ])
    error_message = "Exports and audit buckets must use SSE-KMS with a bucket key."
  }

  assert {
    condition = alltrue([
      for block in aws_s3_bucket_public_access_block.this :
      block.block_public_acls && block.block_public_policy && block.ignore_public_acls && block.restrict_public_buckets
    ]) && length(aws_s3_bucket_public_access_block.this) == 2
    error_message = "Exports and audit buckets must block public access."
  }

  assert {
    condition     = one(aws_s3_bucket_versioning.audit.versioning_configuration).status == "Enabled"
    error_message = "The audit bucket must be versioned."
  }
}

run "root_wiring" {
  command = plan

  assert {
    condition     = module.encryption.database_is_public == false
    error_message = "The root must plan a private ledger."
  }
}
