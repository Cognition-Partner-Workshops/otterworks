data "aws_region" "current" {}

locals {
  endpoint_services = {
    kms            = "shared"
    logs           = "shared"
    secretsmanager = "application"
    sqs            = "application"
    sts            = "application"
    "ecr.api"      = "application"
    "ecr.dkr"      = "application"
    ssm            = "management"
    ssmmessages    = "management"
    ec2messages    = "management"
  }
  endpoint_clients = {
    application-worker = { tier = "application", sg = aws_security_group.worker.id }
    application-app    = { tier = "application", sg = aws_security_group.app.id }
    management-worker  = { tier = "management", sg = aws_security_group.worker.id }
    management-ops     = { tier = "management", sg = aws_security_group.operations.id }
    shared-worker      = { tier = "shared", sg = aws_security_group.worker.id }
    shared-app         = { tier = "shared", sg = aws_security_group.app.id }
    shared-ops         = { tier = "shared", sg = aws_security_group.operations.id }
  }
}

resource "aws_security_group" "endpoint" {
  for_each = toset(values(local.endpoint_services))

  name        = "${var.name}-${each.key}-endpoints"
  description = "Private ${each.key} service endpoints"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_vpc_security_group_ingress_rule" "endpoint_https" {
  for_each = local.endpoint_clients

  security_group_id            = aws_security_group.endpoint[each.value.tier].id
  referenced_security_group_id = each.value.sg
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_egress_rule" "endpoint_https" {
  for_each = local.endpoint_clients

  security_group_id            = each.value.sg
  referenced_security_group_id = aws_security_group.endpoint[each.value.tier].id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_endpoint" "services" {
  for_each = local.endpoint_services

  vpc_id              = aws_vpc.reconciliation.id
  service_name        = "com.amazonaws.${data.aws_region.current.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = local.subnet_ids.endpoint
  security_group_ids  = [aws_security_group.endpoint[each.value].id]

}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.reconciliation.id
  service_name      = "com.amazonaws.${data.aws_region.current.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
}

resource "aws_vpc_security_group_egress_rule" "s3" {
  for_each = {
    app        = aws_security_group.app.id
    worker     = aws_security_group.worker.id
    operations = aws_security_group.operations.id
  }

  security_group_id = each.value
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

output "service_paths" {
  value = merge(
    { for service, endpoint in aws_vpc_endpoint.services : service => endpoint.id },
    { s3 = aws_vpc_endpoint.s3.id },
  )
}
