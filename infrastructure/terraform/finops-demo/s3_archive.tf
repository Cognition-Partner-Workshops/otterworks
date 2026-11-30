# Archive bucket for old event, report and audit exports. No lifecycle rules yet.

resource "aws_s3_bucket" "archive" {
  bucket        = "otterworks-finops-archive-20261130"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "archive" {
  bucket                  = aws_s3_bucket.archive.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
