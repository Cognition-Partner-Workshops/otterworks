variable "name" { type = string }
variable "worker_instance_id" { type = string }
variable "cache_availability_zone" { type = string }
variable "database_subnet_ids" { type = list(string) }
variable "database_is_public" { type = bool }
variable "database_security_group_id" { type = string }
variable "lambda_role_arn" { type = string }
variable "worker_image_uri" { type = string }
variable "database_password" {
  type      = string
  sensitive = true
}

variable "database_force_ssl" {
  description = "Require TLS after all ledger clients have been verified with TLS."
  type        = bool
  default     = false
}

variable "audit_object_lock_retention_days" {
  description = "Approved compliance-mode retention in days; null leaves automatic retention unset."
  type        = number
  default     = null
}

variable "export_log_retention_days" {
  description = "Approved CloudWatch Logs retention in days; null leaves expiration unset."
  type        = number
  default     = null
}
