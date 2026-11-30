resource "aws_s3_bucket" "uploads" {
  bucket        = "${var.run_token}-uploads-${data.aws_caller_identity.current.account_id}"
  force_destroy = true
}

locals {
  upload_data_roles = [aws_iam_role.file_service.arn, aws_iam_role.processor.arn, var.engineer_role_arn]
}

resource "aws_s3_bucket_policy" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowObserverObjectReads"
        Effect    = "Allow"
        Principal = { AWS = var.observer_role_arn }
        Action    = "s3:GetObject"
        Resource  = "${aws_s3_bucket.uploads.arn}/*"
      },
      {
        Sid       = "DenyUnexpectedObjectReaders"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:GetObject"
        Resource  = "${aws_s3_bucket.uploads.arn}/*"
        Condition = {
          ArnNotEquals = { "aws:PrincipalArn" = concat(local.upload_data_roles, [var.observer_role_arn]) }
        }
      },
      {
        Sid       = "DenyUnexpectedObjectActions"
        Effect    = "Deny"
        Principal = "*"
        NotAction = "s3:GetObject"
        Resource  = "${aws_s3_bucket.uploads.arn}/*"
        Condition = {
          ArnNotEquals = { "aws:PrincipalArn" = local.upload_data_roles }
        }
      },
      {
        Sid       = "DenyUnexpectedObjectListing"
        Effect    = "Deny"
        Principal = "*"
        Action    = ["s3:ListBucket", "s3:ListBucketVersions", "s3:ListBucketMultipartUploads"]
        Resource  = aws_s3_bucket.uploads.arn
        Condition = {
          ArnNotEquals = { "aws:PrincipalArn" = local.upload_data_roles }
        }
      },
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.uploads.arn, "${aws_s3_bucket.uploads.arn}/*"]
        Condition = {
          Bool = { "aws:SecureTransport" = "false" }
        }
      },
    ]
  })
}

resource "aws_s3_bucket_public_access_block" "uploads" {
  bucket                  = aws_s3_bucket.uploads.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  rule {
    id     = "${var.run_token}-expire-uploads"
    status = "Enabled"
    filter {}

    expiration {
      days = 3
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_notification" "readiness" {
  bucket = aws_s3_bucket.uploads.id

  queue {
    id            = "${var.run_token}-object-created"
    queue_arn     = aws_sqs_queue.readiness.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "files/"
  }

  depends_on = [aws_sqs_queue_policy.readiness]
}
