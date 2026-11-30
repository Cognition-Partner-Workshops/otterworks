output "exports_kms_rotation_enabled" {
  value = aws_kms_key.operations.enable_key_rotation
}

output "exports_kms_policy_restricts_direct_crypto" {
  value = contains(
    [for stmt in jsondecode(aws_kms_key.operations.policy).Statement : stmt.Sid],
    "DenyDirectCryptoOutsideStorageServices"
    ) && !anytrue([
      for stmt in jsondecode(aws_kms_key.operations.policy).Statement :
      stmt.Effect == "Allow" && try(stmt.Principal.AWS, "") == "*"
  ])
}

output "exports_sse_algorithm" {
  value = one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).apply_server_side_encryption_by_default[0].sse_algorithm
}

output "exports_bucket_key_enabled" {
  value = one(aws_s3_bucket_server_side_encryption_configuration.exports.rule).bucket_key_enabled
}

output "worker_cache_encrypted" {
  value = aws_ebs_volume.worker_cache.encrypted
}
