# Resources left running after a project wound down: four detached volumes,
# a database nobody connects to and a NAT gateway with no traffic.

resource "aws_ebs_volume" "detached" {
  count             = 4
  availability_zone = data.aws_availability_zones.available.names[0]
  size              = 500
  type              = "gp3"

  tags = {
    Name = "finops-idle-data-${count.index + 1}"
  }
}

resource "aws_vpc" "idle" {
  cidr_block           = "10.99.0.0/16"
  enable_dns_hostnames = true

  tags = {
    Name = "finops-idle-vpc"
  }
}

resource "aws_internet_gateway" "idle" {
  vpc_id = aws_vpc.idle.id

  tags = {
    Name = "finops-idle-igw"
  }
}

resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.idle.id
  cidr_block              = "10.99.1.0/24"
  availability_zone       = data.aws_availability_zones.available.names[0]
  map_public_ip_on_launch = false

  tags = {
    Name = "finops-idle-public"
  }
}

resource "aws_subnet" "db" {
  count             = 2
  vpc_id            = aws_vpc.idle.id
  cidr_block        = "10.99.${count.index + 10}.0/24"
  availability_zone = data.aws_availability_zones.available.names[count.index]

  tags = {
    Name = "finops-idle-db-${count.index + 1}"
  }
}

resource "aws_eip" "nat" {
  domain = "vpc"

  tags = {
    Name = "finops-idle-nat-eip"
  }
}

resource "aws_nat_gateway" "idle" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public.id

  tags = {
    Name = "finops-idle-nat"
  }

  depends_on = [aws_internet_gateway.idle]
}

resource "aws_db_subnet_group" "idle" {
  name       = "finops-idle-pg"
  subnet_ids = aws_subnet.db[*].id
}

resource "aws_security_group" "db" {
  name        = "finops-idle-pg"
  description = "No inbound rules: nothing is allowed to connect"
  vpc_id      = aws_vpc.idle.id
}

resource "random_password" "db" {
  length  = 32
  special = false
}

resource "aws_db_instance" "idle" {
  identifier              = "finops-idle-pg"
  engine                  = "postgres"
  engine_version          = "16"
  instance_class          = "db.m6i.large"
  allocated_storage       = 20
  storage_type            = "gp3"
  multi_az                = false
  db_name                 = "reporting"
  username                = "finops"
  password                = random_password.db.result
  db_subnet_group_name    = aws_db_subnet_group.idle.name
  vpc_security_group_ids  = [aws_security_group.db.id]
  publicly_accessible     = false
  skip_final_snapshot     = true
  deletion_protection     = false
  backup_retention_period = 0
}
