resource "aws_subnet" "export_worker" {
  count                   = length(var.availability_zones)
  vpc_id                  = aws_vpc.reconciliation.id
  availability_zone       = var.availability_zones[count.index]
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, 14 + count.index)
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-export-${count.index + 1}" }
}

resource "aws_route_table" "export_worker" {
  vpc_id = aws_vpc.reconciliation.id
  tags   = { Name = "${var.name}-export" }
}

resource "aws_route_table_association" "export_worker" {
  count          = length(var.availability_zones)
  subnet_id      = aws_subnet.export_worker[count.index].id
  route_table_id = aws_route_table.export_worker.id
}

resource "aws_security_group" "export_worker" {
  name        = "${var.name}-export-worker"
  description = "Export Lambda PostgreSQL client"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_vpc_security_group_egress_rule" "export_worker_postgres" {
  security_group_id            = aws_security_group.export_worker.id
  referenced_security_group_id = aws_security_group.database.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_ingress_rule" "postgres_from_export_worker" {
  security_group_id            = aws_security_group.database.id
  referenced_security_group_id = aws_security_group.export_worker.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

output "export_worker_vpc" {
  value = {
    subnet_ids        = aws_subnet.export_worker[*].id
    security_group_id = aws_security_group.export_worker.id
  }
  depends_on = [
    aws_route_table_association.export_worker,
    aws_vpc_security_group_egress_rule.export_worker_postgres,
    aws_vpc_security_group_ingress_rule.postgres_from_export_worker,
  ]
}
