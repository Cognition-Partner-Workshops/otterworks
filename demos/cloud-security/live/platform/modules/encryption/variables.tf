variable "name" { type = string }
variable "worker_instance_id" { type = string }
variable "cache_availability_zone" { type = string }
variable "database_subnet_ids" { type = list(string) }
variable "database_is_public" { type = bool }
variable "database_security_group_id" { type = string }
variable "lambda_role_arn" { type = string }
variable "worker_image_uri" { type = string }
variable "export_worker_vpc" {
  type = object({
    subnet_ids         = list(string)
    security_group_ids = list(string)
  })
  default = null
}
variable "database_password" {
  type      = string
  sensitive = true
}
