terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

variable "name" {
  type = string
}

variable "jar_path" {
  type = string
}

variable "database_name" {
  type = string

  validation {
    condition     = can(regex("^[a-z_][a-z0-9_]*$", var.database_name))
    error_message = "Supply the name of the dedicated preferences database."
  }
}

variable "cluster_arn" {
  type = string
}

variable "database_secret" {
  type = string
}

variable "region" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "subnet_ids" {
  type = list(string)
}

variable "endpoint_group_id" {
  type = string
}

variable "memory_size" {
  type = number
}

variable "log_retention" {
  type = number
}

variable "caller_role_arn" {
  type = string
}
