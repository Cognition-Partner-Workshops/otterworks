output "kms_key_arn" { value = aws_kms_key.reconciliation.arn }
output "kms_alias_name" { value = aws_kms_alias.reconciliation.name }
output "database_secret_arn" { value = aws_secretsmanager_secret.database.arn }
output "database_is_public" { value = aws_db_instance.reconciliation.publicly_accessible }
