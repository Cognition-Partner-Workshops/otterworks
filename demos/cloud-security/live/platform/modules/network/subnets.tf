resource "aws_subnet" "public" {
  count                   = length(var.availability_zones)
  vpc_id                  = aws_vpc.reconciliation.id
  availability_zone       = var.availability_zones[count.index]
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, count.index)
  map_public_ip_on_launch = true
  tags                    = { Name = "${var.name}-app-${count.index + 1}" }
}

resource "aws_route_table_association" "internet" {
  count          = length(var.availability_zones)
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.internet.id
}

resource "aws_instance" "worker" {
  ami                    = var.worker_ami
  instance_type          = "t3.micro"
  subnet_id              = aws_subnet.public[0].id
  vpc_security_group_ids = [aws_security_group.worker.id]
  metadata_options {
    http_tokens = "required"
  }

  tags = { Name = "${var.name}-reconciliation-worker" }
}

resource "aws_instance" "operations" {
  ami                    = var.worker_ami
  instance_type          = "t3.micro"
  subnet_id              = aws_subnet.public[1].id
  vpc_security_group_ids = [aws_security_group.operations.id]

  metadata_options {
    http_tokens = "required"
  }

  tags = { Name = "${var.name}-operations" }
}
