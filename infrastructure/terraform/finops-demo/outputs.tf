output "volume_ids" {
  value = aws_ebs_volume.detached[*].id
}

output "db_instance_id" {
  value = aws_db_instance.idle.identifier
}

output "nat_gateway_id" {
  value = aws_nat_gateway.idle.id
}

output "archive_bucket" {
  value = aws_s3_bucket.archive.bucket
}
