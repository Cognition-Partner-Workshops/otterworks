mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }

  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
}

variables {
  aws_region         = "us-east-1"
  allowed_account_id = "000000000000"
  run_token          = "reconciliation-review"
  expires_at         = "2000-01-01T04:00:00Z"
  fixture_prefix     = "reconciliation-storage-review"
  availability_zone  = "us-east-1a"
}

run "baseline_plan_uses_sse_s3_and_unencrypted_scratch" {
  command = plan

  variables {
    enable_customer_managed_keys = false
  }

  assert {
    condition     = output.exports_sse_algorithm == "AES256"
    error_message = "Baseline exports bucket should use SSE-S3 (AES256)."
  }

  assert {
    condition     = output.exports_bucket_key_enabled == false
    error_message = "Baseline exports bucket should not enable S3 Bucket Key."
  }

  assert {
    condition     = aws_ebs_volume.scratch_baseline.encrypted == false
    error_message = "Baseline detached scratch volume should start unencrypted."
  }

  assert {
    condition     = length(aws_kms_key.reconciliation_storage) == 0
    error_message = "Baseline plan should not provision a customer-managed KMS key."
  }
}

run "cmk_plan_enables_rotating_kms_bucket_key_and_encrypted_lineage" {
  command = plan

  variables {
    enable_customer_managed_keys = true
  }

  assert {
    condition     = aws_kms_key.reconciliation_storage[0].enable_key_rotation == true
    error_message = "Customer-managed KMS key must enable automatic rotation."
  }

  assert {
    condition = contains(
      [for stmt in jsondecode(aws_kms_key.reconciliation_storage[0].policy).Statement : stmt.Sid],
      "DenyDirectCryptoOutsideStorageServices"
    )
    error_message = "KMS key policy must restrict direct cryptographic use outside storage services."
  }

  assert {
    condition     = output.exports_sse_algorithm == "aws:kms" && output.exports_bucket_key_enabled == true
    error_message = "Target exports bucket must use SSE-KMS with S3 Bucket Key enabled."
  }

  assert {
    condition     = aws_ebs_snapshot_copy.scratch_encrypted[0].encrypted == true
    error_message = "Copied scratch snapshot must be encrypted under the customer-managed key."
  }

  assert {
    condition     = aws_ebs_volume.scratch_encrypted[0].encrypted == true
    error_message = "Replacement detached scratch volume must be encrypted under the customer-managed key."
  }
}
