mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_resource "aws_kms_key" {
    defaults = { arn = "arn:aws:kms:us-east-1:111122223333:key/00000000-0000-0000-0000-000000000000" }
  }
}

variables {
  account_id = "111122223333"
  expires    = "2026-12-01T05:00:00Z"
}

run "starting_state_is_sse_s3" {
  command = plan
  variables { kms_enabled = false }

  assert {
    condition     = one(one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"
    error_message = "starting state should be SSE-S3"
  }
  assert {
    condition     = length(aws_kms_key.exports) + length(aws_kms_key.cache) + length(aws_ebs_volume.scratch_encrypted) == 0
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
    condition     = one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).bucket_key_enabled
    error_message = "S3 Bucket Key must be on"
  }
  assert {
    condition     = aws_kms_key.exports[0].enable_key_rotation && aws_kms_key.cache[0].enable_key_rotation
    error_message = "key rotation must be on"
  }
  assert {
    condition = alltrue([
      for s in jsondecode(aws_kms_key.exports[0].policy).Statement :
      s.Sid == "KeyAdministration" ? length(setintersection(toset(s.Action), toset(["kms:Encrypt", "kms:Decrypt", "kms:CreateGrant", "kms:ReEncryptFrom", "kms:GenerateDataKey"]))) == 0 : s.Condition.StringEquals["kms:ViaService"] == "s3.us-east-1.amazonaws.com" && s.Condition.StringEquals["kms:EncryptionContext:aws:s3:arn"] == "arn:aws:s3:::lp-csec-20261130t-storage-recon-exports"
    ])
    error_message = "export key use must be limited to S3 for the exports bucket, with no usage in the admin statement"
  }
  assert {
    condition = alltrue([
      for s in jsondecode(aws_kms_key.cache[0].policy).Statement :
      s.Sid == "KeyAdministration" ? !contains(s.Action, "kms:CreateGrant") && !contains(s.Action, "kms:Decrypt") : s.Condition.StringEquals["kms:ViaService"] == "ec2.us-east-1.amazonaws.com"
    ])
    error_message = "cache key use must be limited to EC2"
  }
  assert {
    condition     = aws_ebs_volume.scratch_encrypted[0].encrypted && aws_ebs_snapshot_copy.scratch_encrypted[0].encrypted
    error_message = "cache copy must be encrypted"
  }
  assert {
    condition     = aws_s3_bucket_public_access_block.exports.block_public_policy && aws_s3_bucket_public_access_block.exports.restrict_public_buckets && aws_s3_bucket_public_access_block.exports.block_public_acls && aws_s3_bucket_public_access_block.exports.ignore_public_acls
    error_message = "bucket must stay private"
  }
}
