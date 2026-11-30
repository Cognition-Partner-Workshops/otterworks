resource "aws_vpc" "reconciliation" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.name }
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.reconciliation.id
  route  = []
  tags   = { Name = "${var.name}-private" }
}

moved {
  from = aws_route_table.internet
  to   = aws_route_table.private
}
