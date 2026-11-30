locals {
  subnet_tiers = {
    workload = 0
    data     = 2
    endpoint = 4
  }
  subnets = merge([
    for tier, offset in local.subnet_tiers : {
      for index, zone in var.availability_zones : "${tier}-${index}" => {
        tier = tier
        zone = zone
        cidr = cidrsubnet(var.vpc_cidr, 4, offset + index)
      }
    }
  ]...)
  subnet_ids = {
    for tier in keys(local.subnet_tiers) : tier => [
      for key, subnet in local.subnets : aws_subnet.private[key].id if subnet.tier == tier
    ]
  }
}

resource "aws_subnet" "private" {
  for_each                = local.subnets
  vpc_id                  = aws_vpc.reconciliation.id
  availability_zone       = each.value.zone
  cidr_block              = each.value.cidr
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-${each.key}" }
}

resource "aws_route_table_association" "private" {
  for_each       = aws_subnet.private
  subnet_id      = each.value.id
  route_table_id = aws_route_table.private.id
}

moved {
  from = aws_subnet.public[0]
  to   = aws_subnet.private["workload-0"]
}

moved {
  from = aws_subnet.public[1]
  to   = aws_subnet.private["workload-1"]
}

moved {
  from = aws_route_table_association.internet[0]
  to   = aws_route_table_association.private["workload-0"]
}

moved {
  from = aws_route_table_association.internet[1]
  to   = aws_route_table_association.private["workload-1"]
}

resource "aws_instance" "worker" {
  ami                         = var.worker_ami
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.private["workload-0"].id
  associate_public_ip_address = false
  vpc_security_group_ids      = [aws_security_group.worker.id]
  iam_instance_profile        = var.worker_instance_profile_name
  metadata_options {
    http_tokens = "required"
  }

  tags = { Name = "${var.name}-reconciliation-worker" }
}

resource "aws_instance" "operations" {
  ami                         = var.worker_ami
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.private["workload-1"].id
  associate_public_ip_address = false
  vpc_security_group_ids      = [aws_security_group.operations.id]
  iam_instance_profile        = var.operations_instance_profile_name

  metadata_options {
    http_tokens = "required"
  }

  tags = { Name = "${var.name}-operations" }
}
