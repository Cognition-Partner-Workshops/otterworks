# Archive bucket for old event, report and audit exports.
# Off by default; set enable_finops_demo_s3_archive = true to create it.

resource "aws_s3_bucket" "archive" {
  count = var.enable_finops_demo_s3_archive ? 1 : 0

  bucket        = var.archive_bucket_name
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "archive" {
  count = var.enable_finops_demo_s3_archive ? 1 : 0

  bucket                  = aws_s3_bucket.archive[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "archive" {
  count = var.enable_finops_demo_s3_archive ? 1 : 0

  bucket = aws_s3_bucket.archive[0].id

  rule {
    id     = "raw-events"
    status = "Enabled"

    filter {
      prefix = "raw-events/"
    }

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 90
      storage_class = "GLACIER_IR"
    }

    # Expiration permanently deletes objects because this bucket is unversioned.
    # Removing the rule only stops future deletions. To retain raw events longer,
    # change or remove expiration before the objects reach day 365.
    expiration {
      days = 365
    }
  }

  rule {
    id     = "reports-archive"
    status = "Enabled"

    filter {
      prefix = "reports-archive/"
    }

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 180
      storage_class = "DEEP_ARCHIVE"
    }
  }

  rule {
    id     = "audit-exports"
    status = "Enabled"

    filter {
      prefix = "audit-exports/"
    }

    transition {
      days          = 90
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 365
      storage_class = "DEEP_ARCHIVE"
    }

    # Audit exports are retained for at least 7 years; no expiration.
  }

  rule {
    id     = "abort-incomplete-multipart"
    status = "Enabled"

    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}
