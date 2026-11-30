terraform {
  required_version = ">= 1.9.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.74.0"
    }
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "exports" {
  bucket = var.bucket_name

  rule {
    bucket_key_enabled = true

    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = var.s3_kms_key_id
    }
  }
}

resource "aws_ebs_volume" "cache" {
  availability_zone = var.availability_zone
  encrypted         = true
  kms_key_id        = var.ebs_kms_key_id
  snapshot_id       = var.encrypted_snapshot_id
  size              = var.volume_size_gib
  type              = var.volume_type

  tags = {
    run_token = var.run_token
    Expires   = var.expires
  }

  lifecycle {
    create_before_destroy = true
  }
}
