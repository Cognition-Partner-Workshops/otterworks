mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "599083837640" }
  }
}

run "starting_state_is_sse_s3" {
  command = plan
  variables { kms_enabled = false }

  assert {
    condition     = one(one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"
    error_message = "starting state should be SSE-S3"
  }
  assert {
    condition     = length(aws_kms_key.exports) == 0 && length(aws_ebs_volume.scratch_encrypted) == 0
    error_message = "starting state should have no KMS key or encrypted copy"
  }
}

run "kms_state" {
  command = plan

  assert {
    condition     = one(one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).apply_server_side_encryption_by_default).sse_algorithm == "aws:kms"
    error_message = "exports bucket must use SSE-KMS"
  }
  assert {
    condition     = one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).bucket_key_enabled == true
    error_message = "S3 Bucket Key must be on"
  }
  assert {
    condition     = aws_kms_key.exports[0].enable_key_rotation && aws_kms_key.cache[0].enable_key_rotation
    error_message = "key rotation must be on"
  }
  assert {
    condition     = strcontains(aws_kms_key.exports[0].policy, "s3.us-east-1.amazonaws.com") && strcontains(aws_kms_key.exports[0].policy, "lp-csec-20261130t-storage-exports")
    error_message = "export key use must be limited to S3 for the exports bucket"
  }
  assert {
    condition     = aws_ebs_volume.scratch_encrypted[0].encrypted && aws_ebs_snapshot_copy.scratch_encrypted[0].encrypted
    error_message = "cache copy must be encrypted"
  }
  assert {
    condition     = aws_s3_bucket_public_access_block.exports.block_public_policy && aws_s3_bucket_public_access_block.exports.restrict_public_buckets
    error_message = "bucket must stay private"
  }
}
