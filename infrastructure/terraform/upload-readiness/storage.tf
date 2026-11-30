resource "aws_s3_bucket" "uploads" {
  bucket        = "${var.run_token}-uploads-${data.aws_caller_identity.current.account_id}"
  force_destroy = true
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
