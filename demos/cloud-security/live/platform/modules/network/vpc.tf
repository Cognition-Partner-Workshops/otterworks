resource "aws_vpc" "reconciliation" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.name }
}

resource "aws_default_security_group" "default" {
  vpc_id = aws_vpc.reconciliation.id
  tags   = { Name = "${var.name}-default-deny" }
}

resource "aws_route_table" "app" {
  vpc_id = aws_vpc.reconciliation.id
  tags   = { Name = "${var.name}-app-private" }
}

resource "aws_route_table" "data" {
  vpc_id = aws_vpc.reconciliation.id
  tags   = { Name = "${var.name}-data-private" }
}

resource "aws_network_acl" "app" {
  vpc_id     = aws_vpc.reconciliation.id
  subnet_ids = [for subnet in aws_subnet.app : subnet.id]

  ingress {
    rule_no    = 100
    action     = "deny"
    protocol   = "tcp"
    from_port  = 22
    to_port    = 22
    cidr_block = "0.0.0.0/0"
  }

  ingress {
    rule_no    = 110
    action     = "deny"
    protocol   = "tcp"
    from_port  = 3389
    to_port    = 3389
    cidr_block = "0.0.0.0/0"
  }

  # Interface endpoint ENIs live in the app subnets.
  ingress {
    rule_no    = 200
    action     = "allow"
    protocol   = "tcp"
    from_port  = 443
    to_port    = 443
    cidr_block = var.vpc_cidr
  }

  # Return traffic: from the data tier, endpoints and the S3 gateway endpoint.
  ingress {
    rule_no    = 300
    action     = "allow"
    protocol   = "tcp"
    from_port  = 1024
    to_port    = 65535
    cidr_block = "0.0.0.0/0"
  }

  egress {
    rule_no    = 100
    action     = "allow"
    protocol   = "tcp"
    from_port  = 443
    to_port    = 443
    cidr_block = "0.0.0.0/0"
  }

  dynamic "egress" {
    for_each = { for index, subnet in aws_subnet.data : index => subnet.cidr_block }
    content {
      rule_no    = 200 + egress.key * 10
      action     = "allow"
      protocol   = "tcp"
      from_port  = 5432
      to_port    = 5432
      cidr_block = egress.value
    }
  }

  dynamic "egress" {
    for_each = { for index, subnet in aws_subnet.data : index => subnet.cidr_block }
    content {
      rule_no    = 250 + egress.key * 10
      action     = "allow"
      protocol   = "tcp"
      from_port  = 6379
      to_port    = 6379
      cidr_block = egress.value
    }
  }

  egress {
    rule_no    = 300
    action     = "allow"
    protocol   = "tcp"
    from_port  = 1024
    to_port    = 65535
    cidr_block = var.vpc_cidr
  }

  tags = { Name = "${var.name}-app" }
}

resource "aws_network_acl" "data" {
  vpc_id     = aws_vpc.reconciliation.id
  subnet_ids = [for subnet in aws_subnet.data : subnet.id]

  dynamic "ingress" {
    for_each = { for index, subnet in aws_subnet.app : index => subnet.cidr_block }
    content {
      rule_no    = 100 + ingress.key * 10
      action     = "allow"
      protocol   = "tcp"
      from_port  = 5432
      to_port    = 5432
      cidr_block = ingress.value
    }
  }

  dynamic "ingress" {
    for_each = { for index, subnet in aws_subnet.app : index => subnet.cidr_block }
    content {
      rule_no    = 150 + ingress.key * 10
      action     = "allow"
      protocol   = "tcp"
      from_port  = 6379
      to_port    = 6379
      cidr_block = ingress.value
    }
  }

  dynamic "egress" {
    for_each = { for index, subnet in aws_subnet.app : index => subnet.cidr_block }
    content {
      rule_no    = 100 + egress.key * 10
      action     = "allow"
      protocol   = "tcp"
      from_port  = 1024
      to_port    = 65535
      cidr_block = egress.value
    }
  }

  tags = { Name = "${var.name}-data" }
}
