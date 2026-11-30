mock_provider "aws" {}

run "encryption_controls" {
  command = plan

  module {
    source = "../../modules/encryption"
  }

  variables {
    name                       = "lp-20000101-xx-payments"
    database_password          = "mock-plan-input-not-a-credential"
    worker_instance_id         = "i-00000000000000000"
    cache_availability_zone    = "us-east-1a"
    database_subnet_ids        = ["subnet-00000000000000000", "subnet-00000000000000001"]
    database_is_public         = false
    database_security_group_id = "sg-00000000000000000"
    lambda_role_arn            = "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-payment-worker"
    worker_image_uri           = "000000000000.dkr.ecr.us-east-1.amazonaws.com/reconciliation:review"
    batch_role_name            = "lp-20000101-xx-payments-batch"
  }

  override_data {
    target          = data.aws_caller_identity.current
    override_during = plan
    values          = { account_id = "000000000000" }
  }

  override_data {
    target          = data.aws_partition.current
    override_during = plan
    values          = { partition = "aws", dns_suffix = "amazonaws.com" }
  }

  override_data {
    target          = data.aws_region.current
    override_during = plan
    values          = { region = "us-east-1" }
  }

  override_resource {
    target          = aws_kms_key.operations
    override_during = plan
    values          = { arn = "arn:aws:kms:us-east-1:000000000000:key/00000000-0000-0000-0000-000000000000" }
  }

  override_resource {
    target          = aws_s3_bucket.exports
    override_during = plan
    values          = { arn = "arn:aws:s3:::lp-20000101-xx-payments-reconciliation-exports" }
  }

  assert {
    condition = aws_kms_key.operations.enable_key_rotation && alltrue([
      for statement in jsondecode(aws_kms_key.operations.policy).Statement :
      try(statement.Principal.AWS == "arn:aws:iam::000000000000:root", false) ||
      try(contains(["sns.amazonaws.com", "logs.us-east-1.amazonaws.com"], statement.Principal.Service), false)
    ])
    error_message = "The operations key must rotate and must not grant access to arbitrary AWS principals."
  }

  assert {
    condition = anytrue([
      for statement in jsondecode(aws_kms_key.operations.policy).Statement :
      try(
        statement.Sid == "BatchExport" &&
        statement.Condition.ArnEquals["aws:PrincipalArn"] == "arn:aws:iam::000000000000:role/lp-20000101-xx-payments-batch" &&
        toset(statement.Action) == toset(["kms:Decrypt", "kms:GenerateDataKey"]),
        false
      )
    ])
    error_message = "The designated batch role must retain scoped decrypt and data-key generation access."
  }

  assert {
    condition = (
      aws_db_instance.reconciliation.storage_encrypted &&
      aws_db_instance.reconciliation.kms_key_id == aws_kms_key.operations.arn &&
      aws_db_instance.reconciliation.backup_retention_period == 7
    )
    error_message = "The ledger and its retained backups must use the operations key."
  }

  assert {
    condition = anytrue([
      for parameter in aws_db_parameter_group.reconciliation.parameter :
      parameter.name == "rds.force_ssl" && parameter.value == "1"
    ])
    error_message = "The PostgreSQL parameter group must require TLS."
  }

  assert {
    condition = (
      aws_ebs_volume.worker_cache.encrypted &&
      aws_ebs_volume.worker_cache.kms_key_id == aws_kms_key.operations.arn
    )
    error_message = "The worker cache volume must be encrypted with the operations key."
  }

  assert {
    condition = (
      aws_sqs_queue.reconciliation.kms_master_key_id == aws_kms_key.operations.arn &&
      aws_sns_topic.events.kms_master_key_id == aws_kms_key.operations.arn &&
      anytrue([
        for statement in jsondecode(aws_kms_key.operations.policy).Statement :
        try(
          statement.Principal.Service == "sns.amazonaws.com" &&
          statement.Condition.StringEquals["kms:EncryptionContext:aws:sns:topicArn"] == "arn:aws:sns:us-east-1:000000000000:lp-20000101-xx-payments-events",
          false
        )
      ])
    )
    error_message = "The queue and topic must both use KMS encryption and SNS must have topic-scoped access."
  }

  assert {
    condition = (
      aws_cloudwatch_log_group.export_worker.kms_key_id == aws_kms_key.operations.arn &&
      aws_cloudwatch_log_group.export_worker.retention_in_days == 30 &&
      anytrue([
        for statement in jsondecode(aws_kms_key.operations.policy).Statement :
        try(statement.Principal.Service == "logs.us-east-1.amazonaws.com" && statement.Condition.ArnEquals["kms:EncryptionContext:aws:logs:arn"] == "arn:aws:logs:us-east-1:000000000000:log-group:/aws/lambda/lp-20000101-xx-payments-export-worker", false)
      ])
    )
    error_message = "The worker log group must retain encrypted logs and have a scoped KMS service grant."
  }

  assert {
    condition = (
      one(one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).apply_server_side_encryption_by_default).sse_algorithm == "aws:kms" &&
      one(aws_s3_bucket_versioning.exports.versioning_configuration).status == "Enabled" &&
      aws_s3_bucket_public_access_block.exports.block_public_policy &&
      aws_s3_bucket_public_access_block.exports.restrict_public_buckets
    )
    error_message = "Exports must be private, versioned and encrypted using SSE-KMS."
  }

  assert {
    condition = anytrue([
      for statement in jsondecode(aws_s3_bucket_policy.exports.policy).Statement :
      statement.Effect == "Deny" && statement.Principal == "*" && statement.Action == "s3:*" &&
      statement.Condition.Bool["aws:SecureTransport"] == "false" &&
      toset(statement.Resource) == toset([aws_s3_bucket.exports.arn, "${aws_s3_bucket.exports.arn}/*"])
    ])
    error_message = "The exports policy must deny insecure transport for the bucket and its objects."
  }

  assert {
    condition = (
      one(aws_s3_bucket_versioning.audit.versioning_configuration).status == "Enabled" &&
      aws_s3_bucket_object_lock_configuration.audit.object_lock_enabled == "Enabled" &&
      one(one(aws_s3_bucket_object_lock_configuration.audit.rule).default_retention).mode == "GOVERNANCE" &&
      one(one(aws_s3_bucket_object_lock_configuration.audit.rule).default_retention).days == 30 &&
      one(aws_s3_bucket_ownership_controls.audit.rule).object_ownership == "BucketOwnerEnforced" &&
      aws_s3_bucket_public_access_block.audit.block_public_acls &&
      aws_s3_bucket_public_access_block.audit.block_public_policy &&
      aws_s3_bucket_public_access_block.audit.ignore_public_acls &&
      aws_s3_bucket_public_access_block.audit.restrict_public_buckets &&
      one(one(aws_s3_bucket_server_side_encryption_configuration.audit.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"
    )
    error_message = "Audit storage must enforce ownership, private access, encryption, versioning and governance retention."
  }
}
