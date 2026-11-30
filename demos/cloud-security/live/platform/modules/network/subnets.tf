moved {
  from = aws_subnet.public
  to   = aws_subnet.app
}

resource "aws_subnet" "app" {
  count                   = length(var.availability_zones)
  vpc_id                  = aws_vpc.reconciliation.id
  availability_zone       = var.availability_zones[count.index]
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, count.index)
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-app-${count.index + 1}" }
}

resource "aws_subnet" "data" {
  count                   = length(var.availability_zones)
  vpc_id                  = aws_vpc.reconciliation.id
  availability_zone       = var.availability_zones[count.index]
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, count.index + length(var.availability_zones))
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-data-${count.index + 1}" }
}

resource "aws_route_table_association" "app" {
  count          = length(var.availability_zones)
  subnet_id      = aws_subnet.app[count.index].id
  route_table_id = aws_route_table.app.id
}

resource "aws_route_table_association" "data" {
  count          = length(var.availability_zones)
  subnet_id      = aws_subnet.data[count.index].id
  route_table_id = aws_route_table.data.id
}

resource "aws_instance" "worker" {
  ami                         = var.worker_ami
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.app[0].id
  associate_public_ip_address = false
  vpc_security_group_ids      = [aws_security_group.worker.id]
  iam_instance_profile        = var.instance_profile_name

  metadata_options {
    http_tokens = "required"
  }

  root_block_device {
    encrypted = true
  }

  tags = { Name = "${var.name}-reconciliation-worker" }
}

resource "aws_instance" "operations" {
  ami                         = var.worker_ami
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.app[1].id
  associate_public_ip_address = false
  vpc_security_group_ids      = [aws_security_group.operations.id]
  iam_instance_profile        = var.instance_profile_name

  metadata_options {
    http_tokens = "required"
  }

  root_block_device {
    encrypted = true
  }

  tags = { Name = "${var.name}-operations" }
}
