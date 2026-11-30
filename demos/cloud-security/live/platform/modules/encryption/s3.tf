resource "aws_s3_bucket" "exports" {
  bucket = "${var.name}-reconciliation-exports"
  tags   = { DataClassification = "confidential-payments" }
}

resource "aws_s3_bucket" "audit" {
  bucket = "${var.name}-reconciliation-audit"
  tags   = { DataClassification = "financial-audit" }
}

locals {
  protected_buckets = {
    exports = aws_s3_bucket.exports
    audit   = aws_s3_bucket.audit
  }
}

resource "aws_s3_bucket_public_access_block" "exports" {
  bucket                  = aws_s3_bucket.exports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_public_access_block" "audit" {
  bucket                  = aws_s3_bucket.audit.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "protected" {
  for_each = local.protected_buckets
  bucket   = each.value.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "exports" {
  bucket = aws_s3_bucket.exports.id

  rule {
    bucket_key_enabled = true

    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.bucket["exports"].arn
    }
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "audit" {
  bucket = aws_s3_bucket.audit.id

  rule {
    bucket_key_enabled = true

    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.bucket["audit"].arn
    }
  }
}

resource "aws_s3_bucket_policy" "tls_only" {
  for_each = local.protected_buckets
  bucket   = each.value.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [each.value.arn, "${each.value.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

resource "aws_s3_bucket_object_lock_configuration" "audit" {
  bucket              = aws_s3_bucket.audit.id
  object_lock_enabled = "Enabled"

  dynamic "rule" {
    for_each = var.audit_object_lock_retention_days == null ? [] : [var.audit_object_lock_retention_days]
    content {
      default_retention {
        mode = "COMPLIANCE"
        days = rule.value
      }
    }
  }

  depends_on = [aws_s3_bucket_versioning.protected["audit"]]
}
