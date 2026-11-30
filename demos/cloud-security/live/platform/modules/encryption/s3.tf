locals {
  protected_buckets = {
    exports = aws_s3_bucket.exports
    audit   = aws_s3_bucket.audit
  }
}

resource "aws_s3_bucket" "exports" {
  bucket = "${var.name}-reconciliation-exports"
  tags   = { DataClassification = "confidential-payments" }
}

resource "aws_s3_bucket" "audit" {
  bucket = "${var.name}-reconciliation-audit"
  tags   = { DataClassification = "financial-audit" }
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each = local.protected_buckets

  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

moved {
  from = aws_s3_bucket_public_access_block.exports
  to   = aws_s3_bucket_public_access_block.this["exports"]
}

resource "aws_s3_bucket_ownership_controls" "this" {
  for_each = local.protected_buckets

  bucket = each.value.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = local.protected_buckets

  bucket = each.value.id

  rule {
    bucket_key_enabled = true

    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.reconciliation.arn
    }
  }
}

moved {
  from = aws_s3_bucket_server_side_encryption_configuration.exports
  to   = aws_s3_bucket_server_side_encryption_configuration.this["exports"]
}

resource "aws_s3_bucket_versioning" "audit" {
  bucket = aws_s3_bucket.audit.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_policy" "this" {
  for_each = local.protected_buckets

  bucket = each.value.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [each.value.arn, "${each.value.arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
      {
        Sid       = "DenyOutdatedTls"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [each.value.arn, "${each.value.arn}/*"]
        Condition = { NumericLessThan = { "s3:TlsVersion" = "1.2" } }
      },
      {
        Sid       = "DenyNonKmsEncryptionHeader"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:PutObject"
        Resource  = "${each.value.arn}/*"
        Condition = {
          Null            = { "s3:x-amz-server-side-encryption" = "false" }
          StringNotEquals = { "s3:x-amz-server-side-encryption" = "aws:kms" }
        }
      },
      {
        Sid       = "DenyOtherKmsKeys"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:PutObject"
        Resource  = "${each.value.arn}/*"
        Condition = {
          Null            = { "s3:x-amz-server-side-encryption-aws-kms-key-id" = "false" }
          StringNotEquals = { "s3:x-amz-server-side-encryption-aws-kms-key-id" = aws_kms_key.reconciliation.arn }
        }
      },
    ]
  })

  depends_on = [aws_s3_bucket_public_access_block.this]
}
