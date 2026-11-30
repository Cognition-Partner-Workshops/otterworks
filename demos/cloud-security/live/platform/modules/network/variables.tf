variable "name" { type = string }
variable "worker_ami" { type = string }
variable "vpc_cidr" { type = string }
variable "availability_zones" {
  type = list(string)
  validation {
    condition     = length(distinct(var.availability_zones)) == 2 && length(var.availability_zones) == 2
    error_message = "Provide two availability zones."
  }
}

variable "worker_instance_profile_name" {
  type    = string
  default = null
}

variable "operations_instance_profile_name" {
  type    = string
  default = null
}

output "writer_instance_id" { value = aws_instance.worker.id }
output "database_security_group_id" { value = aws_security_group.database.id }
output "database_subnet_ids" { value = local.subnet_ids.data }
output "database_is_public" { value = false }
output "workload_subnet_ids" { value = local.subnet_ids.workload }
output "app_security_group_id" { value = aws_security_group.app.id }
