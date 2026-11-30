provider "aws" {
  region              = var.aws_region
  allowed_account_ids = [var.allowed_account_id]

  default_tags {
    tags = {
      run_token   = var.run_token
      Expires     = var.expires_at
      CsecFixture = var.fixture_tag
      Workload    = "reconciliation-storage"
    }
  }
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

resource "aws_kms_key" "reconciliation_storage" {
  count = var.enable_customer_managed_keys ? 1 : 0

  description             = "Customer-managed key for reconciliation exports and scratch storage"
  enable_key_rotation     = true
  deletion_window_in_days = var.kms_deletion_window_in_days

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AccountAdministration"
        Effect = "Allow"
        Principal = {
          AWS = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:root"
        }
        Action   = "kms:*"
        Resource = "*"
      },
      {
        Sid       = "DenyDirectCryptoOutsideStorageServices"
        Effect    = "Deny"
        Principal = { AWS = "*" }
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:ReEncrypt*",
          "kms:GenerateDataKey*"
        ]
        Resource = "*"
        Condition = {
          Bool = {
            "aws:PrincipalIsAWSService" = "false"
          }
          StringNotEquals = {
            "kms:ViaService" = [
              "s3.${var.aws_region}.amazonaws.com",
              "ec2.${var.aws_region}.amazonaws.com"
            ]
          }
        }
      }
    ]
  })

  tags = {
    Name = "${var.fixture_prefix}-cmk"
  }
}

resource "aws_kms_alias" "reconciliation_storage" {
  count = var.enable_customer_managed_keys ? 1 : 0

  name          = "alias/${var.fixture_prefix}-cmk"
  target_key_id = aws_kms_key.reconciliation_storage[0].key_id
}

resource "aws_s3_bucket" "reconciliation_exports" {
  bucket        = "${var.fixture_prefix}-exports"
  force_destroy = true

  tags = {
    Name               = "${var.fixture_prefix}-exports"
    DataClassification = "synthetic-reconciliation-exports"
  }
}

resource "aws_s3_bucket_public_access_block" "reconciliation_exports" {
  bucket                  = aws_s3_bucket.reconciliation_exports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "reconciliation_exports" {
  bucket = aws_s3_bucket.reconciliation_exports.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_policy" "reconciliation_exports" {
  bucket = aws_s3_bucket.reconciliation_exports.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource = [
          aws_s3_bucket.reconciliation_exports.arn,
          "${aws_s3_bucket.reconciliation_exports.arn}/*"
        ]
        Condition = {
          Bool = {
            "aws:SecureTransport" = "false"
          }
        }
      }
    ]
  })
}

resource "aws_s3_bucket_server_side_encryption_configuration" "reconciliation_exports" {
  bucket = aws_s3_bucket.reconciliation_exports.id

  rule {
    bucket_key_enabled = var.enable_customer_managed_keys

    apply_server_side_encryption_by_default {
      sse_algorithm     = var.enable_customer_managed_keys ? "aws:kms" : "AES256"
      kms_master_key_id = var.enable_customer_managed_keys ? aws_kms_key.reconciliation_storage[0].arn : null
    }
  }
}

resource "aws_ebs_volume" "scratch_baseline" {
  availability_zone = var.availability_zone
  size              = var.scratch_volume_size_gib
  type              = "gp3"
  encrypted         = false

  tags = {
    Name        = "${var.fixture_prefix}-scratch-baseline"
    StorageRole = "reconciliation-scratch-baseline"
  }
}

resource "aws_ebs_snapshot" "scratch_source" {
  count = var.enable_customer_managed_keys ? 1 : 0

  volume_id   = aws_ebs_volume.scratch_baseline.id
  description = "Baseline unencrypted snapshot of reconciliation scratch volume"

  tags = {
    Name        = "${var.fixture_prefix}-scratch-source-snap"
    StorageRole = "reconciliation-scratch-source-snapshot"
  }
}

resource "aws_ebs_snapshot_copy" "scratch_encrypted" {
  count = var.enable_customer_managed_keys ? 1 : 0

  source_snapshot_id = aws_ebs_snapshot.scratch_source[0].id
  source_region      = var.aws_region
  encrypted          = true
  kms_key_id         = aws_kms_key.reconciliation_storage[0].arn
  description        = "Encrypted snapshot copy of reconciliation scratch volume under customer-managed key"

  tags = {
    Name        = "${var.fixture_prefix}-scratch-encrypted-snap"
    StorageRole = "reconciliation-scratch-encrypted-snapshot"
  }
}

resource "aws_ebs_volume" "scratch_encrypted" {
  count = var.enable_customer_managed_keys ? 1 : 0

  availability_zone = var.availability_zone
  snapshot_id       = aws_ebs_snapshot_copy.scratch_encrypted[0].id
  size              = var.scratch_volume_size_gib
  type              = "gp3"
  encrypted         = true
  kms_key_id        = aws_kms_key.reconciliation_storage[0].arn

  tags = {
    Name        = "${var.fixture_prefix}-scratch-encrypted"
    StorageRole = "reconciliation-scratch-encrypted"
  }
}
