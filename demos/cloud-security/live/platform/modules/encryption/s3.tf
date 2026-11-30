resource "aws_s3_bucket" "exports" {
  bucket = "${var.name}-reconciliation-exports"
  tags   = { DataClassification = "confidential-payments" }
}

resource "aws_s3_bucket_public_access_block" "exports" {
  bucket                  = aws_s3_bucket.exports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "exports" {
  bucket = aws_s3_bucket.exports.id

  rule {
    bucket_key_enabled = false

    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket" "audit" {
  bucket = "${var.name}-reconciliation-audit"
  tags   = { DataClassification = "financial-audit" }
}
