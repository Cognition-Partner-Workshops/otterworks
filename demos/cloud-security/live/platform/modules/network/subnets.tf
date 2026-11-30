resource "aws_subnet" "private" {
  count                   = length(var.availability_zones)
  vpc_id                  = aws_vpc.reconciliation.id
  availability_zone       = var.availability_zones[count.index]
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, count.index)
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-private-${count.index + 1}" }
}

resource "aws_route_table_association" "private" {
  count          = length(var.availability_zones)
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}

resource "aws_iam_role" "ssm_managed_host" {
  name = "${var.name}-ssm-managed-host"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm_managed_host" {
  role       = aws_iam_role.ssm_managed_host.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "ssm_managed_host" {
  name = "${var.name}-ssm-managed-host"
  role = aws_iam_role.ssm_managed_host.name
}

resource "aws_instance" "worker" {
  ami                         = var.worker_ami
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.private[0].id
  associate_public_ip_address = false
  iam_instance_profile        = aws_iam_instance_profile.ssm_managed_host.name
  vpc_security_group_ids      = [aws_security_group.worker.id]

  metadata_options {
    http_tokens = "required"
  }

  tags = { Name = "${var.name}-reconciliation-worker" }
}

resource "aws_instance" "operations" {
  ami                         = var.worker_ami
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.private[1].id
  associate_public_ip_address = false
  iam_instance_profile        = aws_iam_instance_profile.ssm_managed_host.name
  vpc_security_group_ids      = [aws_security_group.operations.id]

  metadata_options {
    http_tokens = "required"
  }

  tags = { Name = "${var.name}-operations" }
}
