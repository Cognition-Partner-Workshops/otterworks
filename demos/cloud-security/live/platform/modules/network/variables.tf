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

output "writer_instance_id" { value = aws_instance.worker.id }
output "database_security_group_id" { value = aws_security_group.database.id }
output "database_subnet_ids" { value = [for subnet in aws_subnet.public : subnet.id] }
output "database_is_public" { value = true }
