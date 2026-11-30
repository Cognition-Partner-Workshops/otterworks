data "aws_region" "export_worker" {}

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
  description = "Export Lambda PostgreSQL and Secrets Manager client"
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

resource "aws_security_group" "export_worker_secrets" {
  name        = "${var.name}-export-secrets"
  description = "Secrets Manager endpoint for the export Lambda"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_vpc_security_group_egress_rule" "export_worker_secrets" {
  security_group_id            = aws_security_group.export_worker.id
  referenced_security_group_id = aws_security_group.export_worker_secrets.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_ingress_rule" "secrets_from_export_worker" {
  security_group_id            = aws_security_group.export_worker_secrets.id
  referenced_security_group_id = aws_security_group.export_worker.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_endpoint" "export_worker_secrets" {
  vpc_id              = aws_vpc.reconciliation.id
  service_name        = "com.amazonaws.${data.aws_region.export_worker.region}.secretsmanager"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.export_worker[*].id
  security_group_ids  = [aws_security_group.export_worker_secrets.id]
  private_dns_enabled = true
  tags                = { Name = "${var.name}-export-secrets" }
}

resource "aws_vpc_endpoint" "export_worker_services" {
  for_each = toset(["sqs", "logs"])

  vpc_id              = aws_vpc.reconciliation.id
  service_name        = "com.amazonaws.${data.aws_region.export_worker.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.export_worker[*].id
  security_group_ids  = [aws_security_group.export_worker_secrets.id]
  private_dns_enabled = true
  tags                = { Name = "${var.name}-export-${each.key}" }
}

output "export_worker_vpc" {
  value = {
    subnet_ids        = aws_subnet.export_worker[*].id
    security_group_id = aws_security_group.export_worker.id
  }
  depends_on = [
    aws_route_table_association.export_worker,
    aws_vpc_endpoint.export_worker_secrets,
    aws_vpc_endpoint.export_worker_services,
    aws_vpc_security_group_egress_rule.export_worker_postgres,
    aws_vpc_security_group_egress_rule.export_worker_secrets,
    aws_vpc_security_group_ingress_rule.postgres_from_export_worker,
    aws_vpc_security_group_ingress_rule.secrets_from_export_worker,
  ]
}
