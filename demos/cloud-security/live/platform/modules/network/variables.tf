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

variable "redis_auth_token" {
  type        = string
  default     = null
  sensitive   = true
  description = "Optional Redis AUTH token; set only after the application Redis client supports AUTH over TLS."
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}
data "aws_region" "current" {}

output "writer_instance_id" { value = aws_instance.worker.id }
output "database_security_group_id" { value = aws_security_group.database.id }
output "database_subnet_ids" { value = [for subnet in aws_subnet.private : subnet.id] }
output "database_is_public" { value = false }
output "private_subnet_ids" { value = [for subnet in aws_subnet.private : subnet.id] }
output "worker_security_group_id" { value = aws_security_group.worker.id }
output "app_security_group_id" { value = aws_security_group.app.id }
output "s3_vpc_endpoint_id" { value = aws_vpc_endpoint.s3.id }
output "kms_vpc_endpoint_id" { value = aws_vpc_endpoint.kms.id }
