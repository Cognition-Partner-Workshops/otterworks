variable "bucket_name" {
  type        = string
  description = "Name of the existing export bucket."
}

variable "s3_kms_key_id" {
  type        = string
  description = "Optional S3 KMS key ID or ARN. Null uses the AWS-managed aws/s3 key."
  default     = null
}

variable "encrypted_snapshot_id" {
  type        = string
  description = "ID of the completed encrypted copy of the original cache snapshot, verified before use."

  validation {
    condition     = can(regex("^snap-([0-9a-f]{8}|[0-9a-f]{17})$", var.encrypted_snapshot_id))
    error_message = "Supply a snapshot ID (snap- followed by 8 or 17 lowercase hex digits)."
  }
}

variable "ebs_kms_key_id" {
  type        = string
  description = "Optional EBS KMS key ARN. Null inherits the key from the encrypted snapshot."
  default     = null
}

variable "availability_zone" {
  type        = string
  description = "Availability Zone of the original cache volume."
}

variable "volume_size_gib" {
  type        = number
  description = "Size of the original cache volume in GiB."

  validation {
    condition     = var.volume_size_gib >= 1 && floor(var.volume_size_gib) == var.volume_size_gib
    error_message = "The volume size must be a positive integer in GiB."
  }
}

variable "volume_type" {
  type        = string
  description = "EBS volume type of the original cache volume."
}

variable "run_token" {
  type        = string
  description = "Ownership tag value for the sandbox run."
}

variable "expires" {
  type        = string
  description = "Expiry tag value for the sandbox run."
}
