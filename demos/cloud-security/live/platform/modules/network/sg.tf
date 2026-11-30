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

resource "aws_security_group" "export_worker" {
  name        = "${var.name}-export-worker"
  description = "Export worker Lambda (VPC attachment)"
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

resource "aws_security_group" "endpoints" {
  name        = "${var.name}-endpoints"
  description = "Interface VPC endpoints"
  vpc_id      = aws_vpc.reconciliation.id
}

locals {
  database_clients = {
    worker        = aws_security_group.worker.id
    export_worker = aws_security_group.export_worker.id
  }
  endpoint_clients = {
    worker        = aws_security_group.worker.id
    operations    = aws_security_group.operations.id
    export_worker = aws_security_group.export_worker.id
  }
}

resource "aws_vpc_security_group_ingress_rule" "postgres" {
  for_each                     = local.database_clients
  security_group_id            = aws_security_group.database.id
  description                  = "PostgreSQL from ${each.key}"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = each.value
}

resource "aws_vpc_security_group_egress_rule" "postgres" {
  for_each                     = local.database_clients
  security_group_id            = each.value
  description                  = "PostgreSQL to the reconciliation database"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = aws_security_group.database.id
}

resource "aws_vpc_security_group_ingress_rule" "redis" {
  security_group_id            = aws_security_group.cache.id
  description                  = "Redis from the reconciliation worker"
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
  referenced_security_group_id = aws_security_group.worker.id
}

resource "aws_vpc_security_group_egress_rule" "worker_redis" {
  security_group_id            = aws_security_group.worker.id
  description                  = "Redis to the reconciliation cache"
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
  referenced_security_group_id = aws_security_group.cache.id
}

resource "aws_vpc_security_group_ingress_rule" "endpoints" {
  for_each                     = local.endpoint_clients
  security_group_id            = aws_security_group.endpoints.id
  description                  = "HTTPS from ${each.key}"
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  referenced_security_group_id = each.value
}

resource "aws_vpc_security_group_egress_rule" "endpoints" {
  for_each                     = local.endpoint_clients
  security_group_id            = each.value
  description                  = "HTTPS to interface VPC endpoints"
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  referenced_security_group_id = aws_security_group.endpoints.id
}

resource "aws_vpc_security_group_egress_rule" "s3" {
  for_each          = local.endpoint_clients
  security_group_id = each.value
  description       = "HTTPS to S3 through the gateway endpoint"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
}
