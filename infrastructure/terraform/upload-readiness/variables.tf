variable "run_token" {
  type        = string
  description = "Prefix and ownership tag for this upload-readiness run."
  default     = "lp-20261130-ur"
}

variable "expires" {
  type        = string
  description = "RFC3339 expiration time for the run."
  default     = "2026-12-03T20:00:00Z"
}

variable "upload_tenants" {
  type        = list(string)
  description = "Exact tenant IDs whose file-service processes uploads for this run."
  default     = ["ur260-infra"]

  validation {
    condition     = length(var.upload_tenants) > 0 && alltrue([for tenant in var.upload_tenants : can(regex("^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?$", tenant))])
    error_message = "upload_tenants must contain exact lowercase tenant IDs, without wildcards."
  }
}

variable "engineer_role_arn" {
  type        = string
  description = "Cloud-worker engineer IAM role authorized to tear down this bucket."
}

variable "observer_role_arn" {
  type        = string
  description = "Cloud-worker observer IAM role authorized to verify known objects."
}

variable "legacy_file_buckets" {
  type        = list(string)
  description = "Buckets an existing upload tenant used before switching to this run's bucket. file-service keeps read and delete access to their files/ objects so older uploads stay reachable."
  default     = []
}
