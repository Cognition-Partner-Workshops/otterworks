variable "account_id" {
  description = "AWS account ID for the existing fixture resources."
  type        = string
}

variable "region" {
  description = "AWS region for the existing fixture resources."
  type        = string
}

variable "name_prefix" {
  description = "Existing fixture name prefix shared by roles, policies, and resources."
  type        = string
}

variable "resource_names" {
  description = "Existing repository, table, and parameter names without the fixture prefix."
  type = object({
    build_cache    = string
    release_images = string
    reconciliation = string
    configuration  = string
  })
}
