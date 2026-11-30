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

resource "aws_security_group" "vpc_endpoints" {
  name        = "${var.name}-vpc-endpoints"
  description = "Private AWS service interface endpoints"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_vpc_security_group_ingress_rule" "postgres" {
  security_group_id            = aws_security_group.database.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = aws_security_group.worker.id
}

resource "aws_vpc_security_group_ingress_rule" "redis" {
  security_group_id            = aws_security_group.cache.id
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
  referenced_security_group_id = aws_security_group.app.id
}

resource "aws_vpc_security_group_ingress_rule" "vpc_endpoints_from_worker" {
  security_group_id            = aws_security_group.vpc_endpoints.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  referenced_security_group_id = aws_security_group.worker.id
}

resource "aws_vpc_security_group_ingress_rule" "vpc_endpoints_from_operations" {
  security_group_id            = aws_security_group.vpc_endpoints.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  referenced_security_group_id = aws_security_group.operations.id
}

resource "aws_vpc_security_group_egress_rule" "worker_postgres" {
  security_group_id            = aws_security_group.worker.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = aws_security_group.database.id
}

resource "aws_vpc_security_group_egress_rule" "worker_vpc_endpoints" {
  security_group_id            = aws_security_group.worker.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  referenced_security_group_id = aws_security_group.vpc_endpoints.id
}

resource "aws_vpc_security_group_egress_rule" "worker_s3_endpoint" {
  security_group_id = aws_security_group.worker.id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
}

resource "aws_vpc_security_group_egress_rule" "operations_vpc_endpoints" {
  security_group_id            = aws_security_group.operations.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  referenced_security_group_id = aws_security_group.vpc_endpoints.id
}

resource "aws_vpc_security_group_egress_rule" "app_redis" {
  security_group_id            = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
  referenced_security_group_id = aws_security_group.cache.id
}
