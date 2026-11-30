resource "aws_vpc" "reconciliation" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.name }
}

resource "aws_internet_gateway" "public" {
  vpc_id = aws_vpc.reconciliation.id
  tags   = { Name = "${var.name}-public" }
}

resource "aws_route_table" "internet" {
  vpc_id = aws_vpc.reconciliation.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.public.id
  }

  tags = { Name = "${var.name}-internet" }
}

resource "aws_network_acl" "edge" {
  vpc_id     = aws_vpc.reconciliation.id
  subnet_ids = [for subnet in aws_subnet.public : subnet.id]

  ingress {
    rule_no    = 100
    action     = "allow"
    protocol   = "-1"
    from_port  = 0
    to_port    = 0
    cidr_block = "0.0.0.0/0"
  }

  egress {
    rule_no    = 100
    action     = "allow"
    protocol   = "-1"
    from_port  = 0
    to_port    = 0
    cidr_block = "0.0.0.0/0"
  }

  tags = { Name = "${var.name}-edge" }
}
