variable "operator_ssh_cidr" {
  type        = string
  description = "Approved private IPv4 CIDR of the operator network allowed to reach the worker over SSH."
  validation {
    condition = try(
      can(cidrnetmask(var.operator_ssh_cidr)) &&
      tonumber(split("/", var.operator_ssh_cidr)[1]) >= 16 &&
      can(regex("^(10\\.|172\\.(1[6-9]|2[0-9]|3[01])\\.|192\\.168\\.)", var.operator_ssh_cidr)),
      false
    )
    error_message = "Use an operator IPv4 CIDR in 10.0.0.0/8, 172.16.0.0/12, or 192.168.0.0/16 with a prefix of /16 or longer."
  }
}

resource "aws_vpc" "reconciliation" {
  cidr_block = "10.240.0.0/24"
}

resource "aws_subnet" "maintenance" {
  vpc_id                  = aws_vpc.reconciliation.id
  cidr_block              = "10.240.0.0/27"
  availability_zone       = var.availability_zone
  map_public_ip_on_launch = true
}

resource "aws_internet_gateway" "reconciliation" {
  vpc_id = aws_vpc.reconciliation.id
}

resource "aws_route_table" "maintenance" {
  vpc_id = aws_vpc.reconciliation.id
}

resource "aws_route" "internet" {
  route_table_id         = aws_route_table.maintenance.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.reconciliation.id
}

resource "aws_route_table_association" "maintenance" {
  subnet_id      = aws_subnet.maintenance.id
  route_table_id = aws_route_table.maintenance.id
}

resource "aws_security_group" "maintenance" {
  name        = "${var.run_token}-reconciliation-maintenance"
  description = "Operator access to the reconciliation worker"
  vpc_id      = aws_vpc.reconciliation.id
}

resource "aws_vpc_security_group_ingress_rule" "maintenance_ssh" {
  security_group_id = aws_security_group.maintenance.id
  description       = "Reconciliation worker SSH"
  cidr_ipv4         = var.operator_ssh_cidr
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
}

resource "aws_instance" "reconciliation_worker" {
  ami                         = var.worker_ami
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.maintenance.id
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.maintenance.id]

  metadata_options {
    http_tokens = "required"
  }

  root_block_device {
    encrypted = true
  }
}
