terraform {
  required_version = ">= 1.11.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  backend "s3" {
    bucket               = "otterworks-terraform-state"
    key                  = "csec-20261129l/network.tfstate"
    region               = "us-east-1"
    use_lockfile         = true
    workspace_key_prefix = "csec-20261129l/workspaces"
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["599083837640"]

  default_tags {
    tags = {
      run_token = "CSEC_20261129L"
      Expires   = "2026-12-02T17:00:00Z"
    }
  }
}

data "aws_availability_zones" "available" {
  state = "available"
  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

resource "aws_vpc" "fixture" {
  cidr_block           = "10.231.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = "csec-20261129l-fixture" }
}

resource "aws_default_security_group" "fixture" {
  vpc_id = aws_vpc.fixture.id
  tags   = { Name = "csec-20261129l-default" }
}

resource "aws_default_network_acl" "fixture" {
  default_network_acl_id = aws_vpc.fixture.default_network_acl_id

  ingress {
    action     = "allow"
    cidr_block = aws_vpc.fixture.cidr_block
    from_port  = 0
    protocol   = "-1"
    rule_no    = 100
    to_port    = 0
  }
  egress {
    action     = "allow"
    cidr_block = aws_vpc.fixture.cidr_block
    from_port  = 0
    protocol   = "-1"
    rule_no    = 100
    to_port    = 0
  }
  subnet_ids = [for subnet in aws_subnet.private : subnet.id]
  tags       = { Name = "csec-20261129l-private" }
}

resource "aws_default_route_table" "fixture" {
  default_route_table_id = aws_vpc.fixture.default_route_table_id
  tags                   = { Name = "csec-20261129l-private" }
}

resource "aws_subnet" "private" {
  count                   = 2
  vpc_id                  = aws_vpc.fixture.id
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  cidr_block              = cidrsubnet(aws_vpc.fixture.cidr_block, 8, count.index)
  map_public_ip_on_launch = false
  tags                    = { Name = "csec-20261129l-private-${count.index + 1}" }
}

resource "aws_security_group" "ingest" {
  name        = "csec-20261129l-ingest"
  description = "Unattached synthetic ingress fixture"
  vpc_id      = aws_vpc.fixture.id
  tags        = { Name = "csec-20261129l-ingest" }
}

resource "aws_vpc_security_group_ingress_rule" "seed" {
  for_each          = toset(["22", "5432"])
  security_group_id = aws_security_group.ingest.id
  description       = "Synthetic fixture ingress"
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = tonumber(each.value)
  to_port           = tonumber(each.value)
  ip_protocol       = "tcp"
  tags              = { Name = "csec-20261129l-seed-${each.value}" }
}

output "network" {
  value = {
    vpc_id          = aws_vpc.fixture.id
    vpc_arn         = aws_vpc.fixture.arn
    private_subnets = [for subnet in aws_subnet.private : subnet.id]
    subnet_arns     = [for subnet in aws_subnet.private : subnet.arn]
    ingest_id       = aws_security_group.ingest.id
    ingest_arn      = aws_security_group.ingest.arn
    ingress         = { for port, rule in aws_vpc_security_group_ingress_rule.seed : port => rule.security_group_rule_id }
  }
}
