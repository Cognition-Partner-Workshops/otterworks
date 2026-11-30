variable "name" { type = string }
variable "worker_ami" { type = string }
variable "vpc_cidr" { type = string }
variable "availability_zones" {
  type = list(string)
  validation {
    condition     = length(var.availability_zones) == 2
    error_message = "Provide two availability zones."
  }
}

variable "instance_profile_name" {
  description = "Instance profile with SSM Session Manager permissions (for example AmazonSSMManagedInstanceCore) for the worker and operations instances. Owned outside this module."
  type        = string
  default     = null
}

variable "flow_log_retention_days" {
  description = "Retention for VPC flow logs in CloudWatch Logs."
  type        = number
  default     = 365
}

output "writer_instance_id" { value = aws_instance.worker.id }
output "database_security_group_id" { value = aws_security_group.database.id }
output "database_subnet_ids" { value = [for subnet in aws_subnet.data : subnet.id] }
output "database_is_public" { value = false }

output "app_subnet_ids" {
  description = "Private application subnets (worker, operations, interface endpoints, VPC-attached export Lambda)."
  value       = [for subnet in aws_subnet.app : subnet.id]
}

output "export_worker_security_group_id" {
  description = "Security group for the export worker Lambda once it is attached to the VPC."
  value       = aws_security_group.export_worker.id
}

output "flow_log_group_name" { value = aws_cloudwatch_log_group.flow_logs.name }
