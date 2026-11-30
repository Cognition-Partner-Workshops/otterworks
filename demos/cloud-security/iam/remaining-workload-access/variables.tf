variable "partition" {
  type    = string
  default = "aws"

  validation {
    condition     = can(regex("^aws(-[a-z0-9-]+)?$", var.partition))
    error_message = "Use an AWS partition name."
  }
}

variable "account_id" {
  type = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Use a 12-digit AWS account ID."
  }
}

variable "region" {
  type = string

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z0-9]+)+-[0-9]+$", var.region))
    error_message = "Use an AWS region name."
  }
}

variable "role_name_prefix" {
  description = "Prefix of the existing workload role names, including the trailing separator."
  type        = string

  validation {
    condition     = can(regex("^[a-zA-Z0-9+=,.@_-]+-$", var.role_name_prefix))
    error_message = "Use a non-empty IAM role prefix ending in a hyphen."
  }
}

variable "inline_policy_name" {
  description = "Existing inline policy name shared by the workload roles."
  type        = string

  validation {
    condition     = can(regex("^[a-zA-Z0-9+=,.@_-]{1,128}$", var.inline_policy_name))
    error_message = "Use a valid IAM inline policy name."
  }
}

variable "resource_names" {
  description = "Exact existing ECR repository names, DynamoDB table names, and absolute SSM parameter paths."
  type = object({
    build_cache    = string
    release_images = string
    reconciliation = string
    work_queue     = string
    configuration  = string
    rollout        = string
    billing_export = string
  })

  validation {
    condition = (
      alltrue([for name in [var.resource_names.build_cache, var.resource_names.release_images] : can(regex("^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)*$", name))]) &&
      alltrue([for name in [var.resource_names.reconciliation, var.resource_names.work_queue] : can(regex("^[a-zA-Z0-9_.-]{3,255}$", name))]) &&
      alltrue([for name in [var.resource_names.configuration, var.resource_names.rollout, var.resource_names.billing_export] : can(regex("^(/[a-zA-Z0-9_.-]+)+$", name))]) &&
      length(distinct([var.resource_names.build_cache, var.resource_names.release_images])) == 2 &&
      length(distinct([var.resource_names.reconciliation, var.resource_names.work_queue])) == 2 &&
      length(distinct([var.resource_names.configuration, var.resource_names.rollout, var.resource_names.billing_export])) == 3
    )
    error_message = "Use concrete, distinct resource names within each service; SSM paths must start with a slash."
  }
}

variable "restore_baseline" {
  description = "Set only for an authorized rollback to the prior inline policy at the same Terraform addresses."
  type        = bool
  default     = false
}
