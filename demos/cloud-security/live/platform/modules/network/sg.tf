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

resource "aws_vpc_security_group_ingress_rule" "worker_ssh" {
  security_group_id = aws_security_group.worker.id
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "operations_rdp" {
  security_group_id = aws_security_group.operations.id
  ip_protocol       = "tcp"
  from_port         = 3389
  to_port           = 3389
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "postgres" {
  security_group_id = aws_security_group.database.id
  ip_protocol       = "tcp"
  from_port         = 5432
  to_port           = 5432
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "redis" {
  security_group_id = aws_security_group.cache.id
  ip_protocol       = "tcp"
  from_port         = 6379
  to_port           = 6379
  cidr_ipv4         = aws_vpc.reconciliation.cidr_block
}

resource "aws_vpc_security_group_egress_rule" "worker_internet" {
  security_group_id = aws_security_group.worker.id
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}
