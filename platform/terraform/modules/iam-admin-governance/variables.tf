variable "project" {
  description = "Project name"
  type        = string
}

variable "environment" {
  description = "Environment name (dev, staging, prod)"
  type        = string
}

variable "admin_group_name" {
  description = "Existing OtterWorks human admin IAM group to enforce MFA on"
  type        = string
  default     = "OtterworksAdmins"
}

variable "attach_mfa_policy_to_group" {
  description = "Whether to attach the MFA enforcement policy to var.admin_group_name"
  type        = bool
  default     = true
}

variable "automation_trusted_principal_arns" {
  description = "Explicit AWS principal ARNs permitted to assume the short-lived OtterWorks automation role (leave empty until callers are approved)"
  type        = list(string)
  default     = []
}

variable "automation_max_session_duration" {
  description = "Maximum STS session duration in seconds for the OtterWorks automation role"
  type        = number
  default     = 3600

  validation {
    condition     = var.automation_max_session_duration >= 3600 && var.automation_max_session_duration <= 14400
    error_message = "automation_max_session_duration must be between 3600 and 14400 seconds."
  }
}
