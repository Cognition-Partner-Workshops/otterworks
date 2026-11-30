resource "aws_security_group" "worker" {
  name        = "${var.name}-worker"
  description = "Reconciliation worker"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_security_group" "operations" {
  name        = "${var.name}-operations"
  description = "Operations management host"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_security_group" "app" {
  name        = "${var.name}-app"
  description = "Reconciliation application"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_security_group" "database" {
  name        = "${var.name}-database"
  description = "Payment reconciliation database"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_security_group" "cache" {
  name        = "${var.name}-redis"
  description = "Payment reconciliation cache"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_vpc_security_group_ingress_rule" "postgres" {
  for_each = {
    worker = aws_security_group.worker.id
    app    = aws_security_group.app.id
  }

  security_group_id            = aws_security_group.database.id
  referenced_security_group_id = each.value
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

moved {
  from = aws_vpc_security_group_ingress_rule.postgres
  to   = aws_vpc_security_group_ingress_rule.postgres["worker"]
}

resource "aws_vpc_security_group_ingress_rule" "redis" {
  security_group_id            = aws_security_group.cache.id
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
}

resource "aws_vpc_security_group_egress_rule" "postgres" {
  for_each = aws_vpc_security_group_ingress_rule.postgres

  security_group_id            = each.value.referenced_security_group_id
  referenced_security_group_id = each.value.security_group_id
  ip_protocol                  = each.value.ip_protocol
  from_port                    = each.value.from_port
  to_port                      = each.value.to_port
}

resource "aws_vpc_security_group_egress_rule" "redis" {
  security_group_id            = aws_security_group.app.id
  referenced_security_group_id = aws_security_group.cache.id
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
}
