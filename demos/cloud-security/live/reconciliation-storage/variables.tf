variable "aws_region" {
  type        = string
  default     = "us-east-1"
  description = "AWS region for the reconciliation storage sandbox verification."
}

variable "allowed_account_id" {
  type        = string
  description = "Sandbox AWS account ID supplied at runtime."

  validation {
    condition     = can(regex("^[0-9]{12}$", var.allowed_account_id))
    error_message = "allowed_account_id must be a 12-digit AWS account ID."
  }
}

variable "run_token" {
  type        = string
  description = "Approved run ownership label supplied at runtime."
}

variable "expires_at" {
  type        = string
  description = "RFC 3339 expiration timestamp within 24 hours, supplied at runtime."

  validation {
    condition     = can(formatdate("YYYY-MM-DD'T'hh:mm:ssZ", var.expires_at))
    error_message = "expires_at must be a valid RFC 3339 timestamp."
  }
}

variable "fixture_tag" {
  type        = string
  default     = "storage"
  description = "Fixture ownership category tag value."
}

variable "fixture_prefix" {
  type        = string
  description = "Runtime prefix for isolated reconciliation storage fixture resources."

  validation {
    condition     = can(regex("^[a-z0-9-]+$", var.fixture_prefix)) && length(var.fixture_prefix) <= 45
    error_message = "fixture_prefix must be lowercase alphanumeric/hyphen and at most 45 characters."
  }
}

variable "availability_zone" {
  type        = string
  default     = "us-east-1a"
  description = "Availability zone for the detached scratch EBS volume."
}

variable "enable_customer_managed_keys" {
  type        = bool
  default     = false
  description = "False provisions baseline SSE-S3 and unencrypted scratch storage; true enables rotating SSE-KMS with Bucket Key, restricted key policy, and encrypted EBS snapshot/volume lineage."
}

variable "kms_deletion_window_in_days" {
  type        = number
  default     = 7
  description = "KMS key pending-deletion window in days (7-30)."

  validation {
    condition     = var.kms_deletion_window_in_days >= 7 && var.kms_deletion_window_in_days <= 30
    error_message = "kms_deletion_window_in_days must be between 7 and 30."
  }
}

variable "scratch_volume_size_gib" {
  type        = number
  default     = 1
  description = "Size in GiB of the detached reconciliation scratch volume."
}
