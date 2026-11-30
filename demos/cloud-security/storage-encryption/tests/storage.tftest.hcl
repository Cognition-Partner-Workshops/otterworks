mock_provider "aws" {}

variables {
  bucket_name           = "reconciliation-export-fixture"
  encrypted_snapshot_id = "snap-${format("%017x", 1)}"
  availability_zone     = "us-east-1a"
  volume_size_gib       = 1
  volume_type           = "gp3"
  run_token             = "sandbox-test"
  expires               = "2030-01-01"
}

run "encrypted_storage" {
  command = plan

  assert {
    condition = alltrue([
      aws_s3_bucket_server_side_encryption_configuration.exports.bucket == var.bucket_name,
      one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).bucket_key_enabled,
      one(one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).apply_server_side_encryption_by_default).sse_algorithm == "aws:kms",
    ])
    error_message = "The existing bucket must default to SSE-KMS with a Bucket Key."
  }

  assert {
    condition = alltrue([
      aws_ebs_volume.cache.encrypted,
      aws_ebs_volume.cache.snapshot_id == var.encrypted_snapshot_id,
      aws_ebs_volume.cache.availability_zone == var.availability_zone,
      aws_ebs_volume.cache.size == var.volume_size_gib,
      aws_ebs_volume.cache.type == var.volume_type,
      aws_ebs_volume.cache.tags["run_token"] == var.run_token,
      aws_ebs_volume.cache.tags["Expires"] == var.expires,
    ])
    error_message = "The encrypted replacement must use the specified snapshot, geometry and ownership tags."
  }
}

run "reject_missing_snapshot" {
  command = plan

  variables {
    encrypted_snapshot_id = ""
  }

  expect_failures = [var.encrypted_snapshot_id]
}
