output "exports_bucket_name" {
  value = aws_s3_bucket.reconciliation_exports.id
}

output "exports_sse_algorithm" {
  value = one(aws_s3_bucket_server_side_encryption_configuration.reconciliation_exports.rule).apply_server_side_encryption_by_default[0].sse_algorithm
}

output "exports_bucket_key_enabled" {
  value = one(aws_s3_bucket_server_side_encryption_configuration.reconciliation_exports.rule).bucket_key_enabled
}

output "kms_key_id" {
  value = var.enable_customer_managed_keys ? aws_kms_key.reconciliation_storage[0].key_id : null
}

output "kms_key_arn" {
  value = var.enable_customer_managed_keys ? aws_kms_key.reconciliation_storage[0].arn : null
}

output "scratch_baseline_volume_id" {
  value = aws_ebs_volume.scratch_baseline.id
}

output "scratch_source_snapshot_id" {
  value = var.enable_customer_managed_keys ? aws_ebs_snapshot.scratch_source[0].id : null
}

output "scratch_encrypted_snapshot_id" {
  value = var.enable_customer_managed_keys ? aws_ebs_snapshot_copy.scratch_encrypted[0].id : null
}

output "scratch_encrypted_volume_id" {
  value = var.enable_customer_managed_keys ? aws_ebs_volume.scratch_encrypted[0].id : null
}
