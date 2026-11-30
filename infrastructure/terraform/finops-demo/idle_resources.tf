# Supporting infrastructure retained after the idle-resource cleanup.
# Off by default; set enable_finops_demo_idle_resources = true to create them.

locals {
  idle = var.enable_finops_demo_idle_resources ? 1 : 0
}

resource "aws_vpc" "idle" {
  count = local.idle

  cidr_block           = "10.99.0.0/16"
  enable_dns_hostnames = true

  tags = {
    Name = "finops-idle-vpc"
  }
}

resource "aws_internet_gateway" "idle" {
  count = local.idle

  vpc_id = aws_vpc.idle[0].id

  tags = {
    Name = "finops-idle-igw"
  }
}

resource "aws_subnet" "public" {
  count = local.idle

  vpc_id                  = aws_vpc.idle[0].id
  cidr_block              = "10.99.1.0/24"
  availability_zone       = data.aws_availability_zones.available.names[0]
  map_public_ip_on_launch = false

  tags = {
    Name = "finops-idle-public"
  }
}

resource "aws_subnet" "db" {
  count             = 2 * local.idle
  vpc_id            = aws_vpc.idle[0].id
  cidr_block        = "10.99.${count.index + 10}.0/24"
  availability_zone = data.aws_availability_zones.available.names[count.index]

  tags = {
    Name = "finops-idle-db-${count.index + 1}"
  }
}

resource "aws_db_subnet_group" "idle" {
  count = local.idle

  name       = "finops-idle-pg"
  subnet_ids = aws_subnet.db[*].id
}

resource "aws_security_group" "db" {
  count = local.idle

  name        = "finops-idle-pg"
  description = "No inbound rules: nothing is allowed to connect"
  vpc_id      = aws_vpc.idle[0].id
}

resource "random_password" "db" {
  count = local.idle

  length  = 32
  special = false
}
