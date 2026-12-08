output "key_arn" {
  description = "ARN of the app-layer customer managed KMS key"
  value       = aws_kms_key.app.arn
}

output "alias_name" {
  description = "Alias of the app-layer customer managed KMS key"
  value       = aws_kms_alias.app.name
}
