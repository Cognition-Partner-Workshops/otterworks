# ------------------------------------------------------------------------------
# OtterWorks Platform - IAM Admin Governance Wiring
# Kept in a dedicated root file so IAM governance evolves independently of VPC,
# EKS, and ECR changes in main.tf.
# ------------------------------------------------------------------------------

variable "enable_iam_admin_governance" {
  description = "Enable OtterWorks IAM admin MFA enforcement and automation role governance"
  type        = bool
  default     = true
}

variable "otterworks_admin_group_name" {
  description = "OtterWorks human admin IAM group name for MFA enforcement"
  type        = string
  default     = "OtterworksAdmins"
}

variable "attach_mfa_policy_to_admin_group" {
  description = "Attach the MFA enforcement policy to var.otterworks_admin_group_name"
  type        = bool
  default     = true
}

variable "automation_trusted_principal_arns" {
  description = "Principal ARNs allowed to assume the short-lived OtterWorks automation role"
  type        = list(string)
  default     = []
}

module "iam_admin_governance" {
  count  = var.enable_iam_admin_governance ? 1 : 0
  source = "./modules/iam-admin-governance"

  project                           = "otterworks"
  environment                       = var.environment
  admin_group_name                  = var.otterworks_admin_group_name
  attach_mfa_policy_to_group        = var.attach_mfa_policy_to_admin_group
  automation_trusted_principal_arns = var.automation_trusted_principal_arns
}

output "enforce_mfa_policy_arn" {
  description = "ARN of the OtterWorks admin MFA enforcement IAM policy"
  value       = try(module.iam_admin_governance[0].enforce_mfa_policy_arn, null)
}

output "automation_boundary_policy_arn" {
  description = "ARN of the OtterWorks automation permissions boundary policy"
  value       = try(module.iam_admin_governance[0].automation_boundary_policy_arn, null)
}

output "otterworks_automation_role_arn" {
  description = "ARN of the short-lived OtterWorks automation role"
  value       = try(module.iam_admin_governance[0].otterworks_automation_role_arn, null)
}
