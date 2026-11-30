terraform {
  required_version = ">= 1.9.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "database_security_group_id" {
  description = "Security group attached to the private PostgreSQL database."
  type        = string
}

variable "approved_workload_security_group_id" {
  description = "Security group attached only to the approved workload."
  type        = string
}

variable "tags" {
  description = "Ownership and lifecycle tags for the ingress rule."
  type        = map(string)
}

resource "aws_vpc_security_group_ingress_rule" "postgres" {
  security_group_id            = var.database_security_group_id
  referenced_security_group_id = var.approved_workload_security_group_id
  description                  = "PostgreSQL from the approved workload security group"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  tags                         = var.tags
}
