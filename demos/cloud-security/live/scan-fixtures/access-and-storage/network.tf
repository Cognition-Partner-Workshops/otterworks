resource "aws_vpc" "reconciliation" {
  cidr_block = "10.240.0.0/24"
}

resource "aws_subnet" "maintenance" {
  vpc_id                  = aws_vpc.reconciliation.id
  cidr_block              = "10.240.0.0/27"
  availability_zone       = var.availability_zone
  map_public_ip_on_launch = false
}

resource "aws_security_group" "maintenance" {
  name        = "${var.run_token}-reconciliation-maintenance"
  description = "Operator access to the reconciliation worker"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_vpc_security_group_ingress_rule" "maintenance_ssh" {
  security_group_id = aws_security_group.maintenance.id
  description       = "Reconciliation worker SSH"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
}

resource "aws_network_interface" "maintenance" {
  description     = "Reconciliation worker maintenance interface"
  subnet_id       = aws_subnet.maintenance.id
  security_groups = [aws_security_group.maintenance.id]
}
