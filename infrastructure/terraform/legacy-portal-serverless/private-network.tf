data "aws_availability_zones" "private" {
  count = var.private ? 1 : 0
  state = "available"
  filter {
    name   = "zone-type"
    values = ["availability-zone"]
  }
}

resource "aws_vpc" "run" {
  count                = var.private ? 1 : 0
  cidr_block           = "10.90.0.0/24"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = local.name }
}

resource "aws_subnet" "run" {
  count                   = var.private ? 2 : 0
  vpc_id                  = aws_vpc.run[0].id
  availability_zone       = data.aws_availability_zones.private[0].names[count.index]
  cidr_block              = cidrsubnet(aws_vpc.run[0].cidr_block, 2, count.index)
  map_public_ip_on_launch = false
  tags                    = { Name = "${local.name}-private-${count.index}" }
}

resource "aws_route_table" "run" {
  count  = var.private ? 1 : 0
  vpc_id = aws_vpc.run[0].id
}

resource "aws_route_table_association" "run" {
  count          = var.private ? 2 : 0
  subnet_id      = aws_subnet.run[count.index].id
  route_table_id = aws_route_table.run[0].id
}

resource "aws_security_group" "endpoints" {
  count       = var.private ? 1 : 0
  name        = "${local.name}-endpoints"
  description = "HTTPS to the run's endpoints from the isolated VPC"
  vpc_id      = aws_vpc.run[0].id
}

resource "aws_vpc_security_group_ingress_rule" "endpoints" {
  count             = var.private ? 1 : 0
  security_group_id = aws_security_group.endpoints[0].id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = aws_vpc.run[0].cidr_block
}

resource "aws_vpc_endpoint" "interface" {
  for_each            = var.private ? toset(["ssm", "ssmmessages", "ec2messages", "logs", "sts", "secretsmanager"]) : toset([])
  vpc_id              = aws_vpc.run[0].id
  service_name        = "com.amazonaws.${var.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = aws_subnet.run[*].id
  security_group_ids  = [aws_security_group.endpoints[0].id]
}

resource "aws_vpc_endpoint" "s3" {
  count             = var.private ? 1 : 0
  vpc_id            = aws_vpc.run[0].id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.run[0].id]
}
