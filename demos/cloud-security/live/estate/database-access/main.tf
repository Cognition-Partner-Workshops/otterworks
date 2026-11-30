terraform {
  required_version = ">= 1.11.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}

variable "account_id" {
  description = "Sandbox account that owns the fixture. Supplied at run time, never committed."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be a 12-digit AWS account ID."
  }
}

variable "name_prefix" {
  description = "Name prefix of the existing network fixture. Supplied at run time."
  type        = string
}

variable "fixture_tags" {
  description = "Run tags already on the fixture rules (run_token, Expires, CsecFixture). Supplied at run time."
  type        = map(string)
}

variable "application_ingress_rule_id" {
  description = "Existing application-to-database ingress rule, adopted into state without change."
  type        = string
}

data "aws_security_group" "database" {
  tags = { Name = "${var.name_prefix}-pg" }
}

data "aws_security_group" "application" {
  tags = { Name = "${var.name_prefix}-app" }
}

import {
  to = aws_vpc_security_group_ingress_rule.application_database
  id = var.application_ingress_rule_id
}

# The application workload is the only database ingress source.
resource "aws_vpc_security_group_ingress_rule" "application_database" {
  security_group_id            = data.aws_security_group.database.id
  referenced_security_group_id = data.aws_security_group.application.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  tags                         = merge(var.fixture_tags, { Name = "${var.name_prefix}-app-pg-ingress" })
}

output "database_ingress_sources" {
  value = [aws_vpc_security_group_ingress_rule.application_database.referenced_security_group_id]
}
