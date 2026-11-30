mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }

  mock_data "aws_partition" {
    defaults = { partition = "aws", dns_suffix = "amazonaws.com" }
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
}

run "encryption_controls" {
  command = apply

  module {
    source = "../../modules/encryption"
  }

  variables {
    name                             = "lp-20000101-xx-payments"
    worker_instance_id               = "i-00000000000000000"
    cache_availability_zone          = "us-east-1a"
    database_subnet_ids              = ["subnet-00000000000000000", "subnet-00000000000000001"]
    database_is_public               = false
    database_security_group_id       = "sg-00000000000000000"
    lambda_role_arn                  = "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-payment-worker"
    database_force_ssl               = true
    audit_object_lock_retention_days = 365
    export_log_retention_days        = 30
  }

  override_resource {
    target = aws_kms_key.volume["ledger"]
    values = { arn = "arn:aws:kms:us-east-1:000000000000:key/10000000-0000-0000-0000-000000000000" }
  }

  override_resource {
    target = aws_kms_key.volume["cache"]
    values = { arn = "arn:aws:kms:us-east-1:000000000000:key/20000000-0000-0000-0000-000000000000" }
  }

  override_resource {
    target = aws_kms_key.bucket["exports"]
    values = { arn = "arn:aws:kms:us-east-1:000000000000:key/30000000-0000-0000-0000-000000000000" }
  }

  override_resource {
    target = aws_kms_key.bucket["audit"]
    values = { arn = "arn:aws:kms:us-east-1:000000000000:key/40000000-0000-0000-0000-000000000000" }
  }

  override_resource {
    target = aws_kms_key.export_logs
    values = { arn = "arn:aws:kms:us-east-1:000000000000:key/50000000-0000-0000-0000-000000000000" }
  }

  assert {
    condition = (
      aws_kms_key.operations.enable_key_rotation &&
      alltrue([for statement in jsondecode(aws_kms_key.operations.policy).Statement :
      statement.Principal.AWS != "*"]) &&
      one([for statement in jsondecode(aws_kms_key.operations.policy).Statement :
      statement.Principal.AWS if statement.Sid == "BatchExport"]) == "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-batch" &&
      toset(one([for statement in jsondecode(aws_kms_key.operations.policy).Statement :
      statement.Action if statement.Sid == "BatchExport"])) == toset(["kms:Decrypt", "kms:GenerateDataKey"])
    )
    error_message = "The rotating operations key must have no public principal and preserve only the batch role's two data operations."
  }

  assert {
    condition = (
      aws_db_instance.reconciliation.storage_encrypted &&
      aws_db_instance.reconciliation.kms_key_id == aws_kms_key.volume["ledger"].arn &&
      aws_db_instance.reconciliation.backup_retention_period == 7 &&
      !aws_db_instance.reconciliation.skip_final_snapshot &&
      one(aws_db_parameter_group.reconciliation.parameter).value == "1"
    )
    error_message = "The ledger must encrypt storage and its retained backups, and require TLS when all clients are ready."
  }

  assert {
    condition = (
      aws_sqs_queue.reconciliation.sqs_managed_sse_enabled &&
      aws_sns_topic.events.kms_master_key_id == "alias/aws/sns" &&
      aws_lambda_function.export_worker.environment[0].variables.QUEUE_URL == aws_sqs_queue.reconciliation.url
    )
    error_message = "The queue and topic must encrypt messages without changing the export worker's queue wiring."
  }

  assert {
    condition = (
      one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).bucket_key_enabled &&
      one(one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).apply_server_side_encryption_by_default).sse_algorithm == "aws:kms" &&
      one(one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).apply_server_side_encryption_by_default).kms_master_key_id == aws_kms_key.bucket["exports"].arn &&
      one([for statement in jsondecode(aws_kms_key.bucket["exports"].policy).Statement :
      statement.Principal.AWS if statement.Sid == "BucketEncryptionViaS3"]) == "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-reconcile" &&
      one([for statement in jsondecode(aws_kms_key.bucket["exports"].policy).Statement :
      statement.Condition.StringEquals["kms:ViaService"] if statement.Sid == "BucketEncryptionViaS3"]) == "s3.us-east-1.amazonaws.com"
    )
    error_message = "The exports bucket must use its own key and preserve reconciliation's access through S3."
  }

  assert {
    condition = (
      alltrue([for config in aws_s3_bucket_versioning.protected :
      one(config.versioning_configuration).status == "Enabled"]) &&
      alltrue([for policy in aws_s3_bucket_policy.tls_only :
        one(jsondecode(policy.policy).Statement).Effect == "Deny" &&
        one(jsondecode(policy.policy).Statement).Condition.Bool["aws:SecureTransport"] == "false"
      ])
    )
    error_message = "Both buckets must enable versioning and deny plaintext transport."
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.audit.block_public_acls &&
      aws_s3_bucket_public_access_block.audit.block_public_policy &&
      aws_s3_bucket_public_access_block.audit.ignore_public_acls &&
      aws_s3_bucket_public_access_block.audit.restrict_public_buckets &&
      one(one(aws_s3_bucket_server_side_encryption_configuration.audit.rule).apply_server_side_encryption_by_default).sse_algorithm == "aws:kms" &&
      one(one(aws_s3_bucket_server_side_encryption_configuration.audit.rule).apply_server_side_encryption_by_default).kms_master_key_id == aws_kms_key.bucket["audit"].arn &&
      aws_s3_bucket_object_lock_configuration.audit.object_lock_enabled == "Enabled" &&
      one(one(aws_s3_bucket_object_lock_configuration.audit.rule).default_retention).mode == "COMPLIANCE" &&
      one(one(aws_s3_bucket_object_lock_configuration.audit.rule).default_retention).days == 365
    )
    error_message = "Audit objects must be private, encrypted and subject to Object Lock with the approved default if supplied."
  }

  assert {
    condition = (
      aws_ebs_volume.worker_cache.encrypted &&
      aws_ebs_volume.worker_cache.kms_key_id == aws_kms_key.volume["cache"].arn &&
      aws_volume_attachment.worker_cache.volume_id == aws_ebs_volume.worker_cache.id &&
      aws_volume_attachment.worker_cache.instance_id == var.worker_instance_id
    )
    error_message = "The worker must keep its cache attachment with a customer-managed encryption key."
  }

  assert {
    condition = (
      aws_cloudwatch_log_group.export_worker.kms_key_id == aws_kms_key.export_logs.arn &&
      aws_cloudwatch_log_group.export_worker.retention_in_days == 30 &&
      one([for statement in jsondecode(aws_kms_key.export_logs.policy).Statement :
      statement.Principal.Service if statement.Sid == "ExportLogGroupEncryption"]) == "logs.us-east-1.amazonaws.com" &&
      one([for statement in jsondecode(aws_kms_key.export_logs.policy).Statement :
      statement.Condition.ArnEquals["kms:EncryptionContext:aws:logs:arn"] if statement.Sid == "ExportLogGroupEncryption"]) == "arn:aws:logs:us-east-1:000000000000:log-group:/aws/lambda/lp-20000101-xx-payments-export-worker"
    )
    error_message = "CloudWatch Logs must retain events for the configured period and have key access scoped to the export log group."
  }
}
