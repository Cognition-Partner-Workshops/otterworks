# Archive bucket for old event, report and audit exports. No lifecycle rules yet.

resource "aws_s3_bucket" "archive" {
  count = var.enable_s3_archive ? 1 : 0

  bucket        = "otterworks-finops-archive-20261130"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "archive" {
  count = var.enable_s3_archive ? 1 : 0

  bucket                  = aws_s3_bucket.archive[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
