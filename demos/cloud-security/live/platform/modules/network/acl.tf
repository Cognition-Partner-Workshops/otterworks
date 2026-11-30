locals {
  subnet_cidrs = {
    for tier in keys(local.subnet_tiers) : tier => [
      for subnet in local.subnets : subnet.cidr if subnet.tier == tier
    ]
  }
  acl_flows = {
    workload = {
      ingress = [
        { peer = "data", from = 1024, to = 65535 },
        { peer = "endpoint", from = 1024, to = 65535 },
        { peer = "s3_gateway", from = 1024, to = 65535 },
      ]
      egress = [
        { peer = "data", from = 5432, to = 5432 },
        { peer = "data", from = 6379, to = 6379 },
        { peer = "endpoint", from = 443, to = 443 },
        { peer = "s3_gateway", from = 443, to = 443 },
      ]
    }
    data = {
      ingress = [
        { peer = "workload", from = 5432, to = 5432 },
        { peer = "workload", from = 6379, to = 6379 },
      ]
      egress = [
        { peer = "workload", from = 1024, to = 65535 },
      ]
    }
    endpoint = {
      ingress = [
        { peer = "workload", from = 443, to = 443 },
      ]
      egress = [
        { peer = "workload", from = 1024, to = 65535 },
      ]
    }
  }
  acl_rules = {
    for tier, directions in local.acl_flows : tier => {
      for direction, flows in directions : direction => flatten([
        for flow in flows : [
          for cidr in local.acl_peer_cidrs[flow.peer] : merge(flow, { cidr = cidr })
        ]
      ])
    }
  }
  # ACLs cannot reference an AWS-managed prefix list. The gateway route and security groups constrain this leg to S3.
  acl_peer_cidrs = merge(local.subnet_cidrs, { s3_gateway = ["0.0.0.0/0"] })
}

resource "aws_network_acl" "private" {
  for_each   = local.acl_rules
  vpc_id     = aws_vpc.reconciliation.id
  subnet_ids = local.subnet_ids[each.key]

  dynamic "ingress" {
    for_each = each.value.ingress
    content {
      rule_no    = 100 + ingress.key
      action     = "allow"
      protocol   = "tcp"
      from_port  = ingress.value.from
      to_port    = ingress.value.to
      cidr_block = ingress.value.cidr
    }
  }

  dynamic "egress" {
    for_each = each.value.egress
    content {
      rule_no    = 100 + egress.key
      action     = "allow"
      protocol   = "tcp"
      from_port  = egress.value.from
      to_port    = egress.value.to
      cidr_block = egress.value.cidr
    }
  }

  tags = { Name = "${var.name}-${each.key}" }
}

moved {
  from = aws_network_acl.edge
  to   = aws_network_acl.private["workload"]
}
