terraform {
  required_version = ">= 1.9.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "run_token" {
  type = string
  validation {
    condition     = can(regex("^lp-[0-9]{8}-[a-z]{2}$", var.run_token))
    error_message = "Use a unique, run-scoped lp-YYYYMMDD-xx token."
  }
}

variable "availability_zone" {
  type = string
}

variable "worker_ami" {
  type = string
}

resource "aws_s3_bucket" "reconciliation_exports" {
  bucket = "${var.run_token}-reconciliation-exports"
  tags = {
    DataClassification = "restricted"
    DataPurpose        = "customer-payment-reconciliation-exports"
  }
}

resource "aws_kms_key" "reconciliation_exports" {
  description         = "${var.run_token} reconciliation export bucket"
  enable_key_rotation = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "reconciliation_exports" {
  bucket = aws_s3_bucket.reconciliation_exports.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.reconciliation_exports.arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_versioning" "reconciliation_exports" {
  bucket = aws_s3_bucket.reconciliation_exports.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "reconciliation_exports" {
  bucket                  = aws_s3_bucket.reconciliation_exports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "reconciliation_exports" {
  bucket = aws_s3_bucket.reconciliation_exports.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyNonKmsWrites"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:PutObject"
        Resource  = "${aws_s3_bucket.reconciliation_exports.arn}/*"
        Condition = {
          StringNotEquals = { "s3:x-amz-server-side-encryption" = "aws:kms" }
        }
      },
      {
        Sid       = "DenyWritesWithoutExportKey"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:PutObject"
        Resource  = "${aws_s3_bucket.reconciliation_exports.arn}/*"
        Condition = {
          StringNotEquals = { "s3:x-amz-server-side-encryption-aws-kms-key-id" = aws_kms_key.reconciliation_exports.arn }
        }
      },
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.reconciliation_exports.arn, "${aws_s3_bucket.reconciliation_exports.arn}/*"]
        Condition = {
          Bool = { "aws:SecureTransport" = "false" }
        }
      }
    ]
  })
}

resource "aws_kms_key" "reconciliation_cache" {
  description         = "${var.run_token} reconciliation cache volume"
  enable_key_rotation = true
}

resource "aws_ebs_volume" "reconciliation_cache" {
  availability_zone = var.availability_zone
  size              = 1
  type              = "gp3"
  encrypted         = true
  kms_key_id        = aws_kms_key.reconciliation_cache.arn
  tags              = { Name = "${var.run_token}-reconciliation-cache" }
}

resource "aws_volume_attachment" "reconciliation_cache" {
  device_name = "/dev/sdf"
  volume_id   = aws_ebs_volume.reconciliation_cache.id
  instance_id = aws_instance.reconciliation_worker.id
}

output "export_bucket" {
  value = aws_s3_bucket.reconciliation_exports.id
}

output "cache_volume" {
  value = aws_ebs_volume.reconciliation_cache.id
}
