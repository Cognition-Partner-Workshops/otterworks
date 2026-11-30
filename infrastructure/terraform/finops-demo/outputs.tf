output "archive_bucket" {
  value = one(aws_s3_bucket.archive[*].bucket)
}
