variable "maintenance_ingress_rule_id" {
  description = "Existing maintenance-to-database ingress rule, adopted into state without change."
  type        = string
}

data "aws_security_group" "maintenance" {
  tags = { Name = "${var.name_prefix}-maint" }
}

import {
  to = aws_vpc_security_group_ingress_rule.maintenance_database
  id = var.maintenance_ingress_rule_id
}

resource "aws_vpc_security_group_ingress_rule" "maintenance_database" {
  security_group_id            = data.aws_security_group.database.id
  referenced_security_group_id = data.aws_security_group.maintenance.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  tags                         = merge(var.fixture_tags, { Name = "${var.name_prefix}-maint-pg-ingress" })
}
