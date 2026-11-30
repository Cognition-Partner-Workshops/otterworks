mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }

  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }

  mock_data "aws_region" {
    defaults = { region = "us-east-1" }
  }
}

run "production_ledger_is_private" {
  command = plan

  variables {
    run_token         = "lp-20000101-xx"
    started_at        = "2000-01-01T00:00:00Z"
    worker_ami        = "ami-00000000000000000"
    worker_image_uri  = "000000000000.dkr.ecr.us-east-1.amazonaws.com/reconciliation:review"
    oidc_provider_arn = "arn:aws:iam::000000000000:oidc-provider/issuer.example.invalid"
    oidc_issuer       = "issuer.example.invalid"
    database_password = "mock-plan-input-not-a-credential"
  }

  assert {
    condition     = !module.network.database_is_public && length(module.network.database_subnet_ids) == 2
    error_message = "The production ledger must receive a private, two-AZ subnet group."
  }
}

run "private_workload_paths" {
  command = plan

  module {
    source = "../../modules/network"
  }

  variables {
    name                             = "lp-20000101-xx-payments"
    worker_ami                       = "ami-00000000000000000"
    vpc_cidr                         = "10.72.0.0/16"
    availability_zones               = ["us-east-1a", "us-east-1b"]
    worker_instance_profile_name     = "mock-worker-ssm"
    operations_instance_profile_name = "mock-operations-ssm"
  }

  assert {
    condition = (
      length(aws_route_table.private.route) == 0 &&
      toset(keys(aws_route_table_association.private)) == toset(keys(aws_subnet.private)) &&
      alltrue([for subnet in aws_subnet.private : !subnet.map_public_ip_on_launch]) &&
      !aws_instance.worker.associate_public_ip_address &&
      !aws_instance.operations.associate_public_ip_address
    )
    error_message = "All tiers must use the private route table, with no public IPs or internet default route."
  }

  assert {
    condition = (
      aws_instance.worker.iam_instance_profile == var.worker_instance_profile_name &&
      aws_instance.operations.iam_instance_profile == var.operations_instance_profile_name &&
      alltrue([for service in ["ssm", "ssmmessages", "ec2messages"] :
        aws_vpc_endpoint.services[service].private_dns_enabled
      ]) &&
      toset(keys(aws_vpc_security_group_egress_rule.endpoint_https)) ==
      toset(["management-worker", "management-ops", "application-worker", "application-app", "shared-worker", "shared-app", "shared-ops"])
    )
    error_message = "Managed worker and operations access must use their instance profiles and private SSM endpoints."
  }

  assert {
    condition = (
      toset(keys(aws_vpc_security_group_ingress_rule.postgres)) == toset(["worker", "app"]) &&
      alltrue([for rule in concat(
        values(aws_vpc_security_group_ingress_rule.postgres), values(aws_vpc_security_group_egress_rule.postgres)
        ) : rule.ip_protocol == "tcp" && rule.from_port == 5432 && rule.to_port == 5432 && rule.cidr_ipv4 == null
      ]) &&
      aws_vpc_security_group_ingress_rule.redis.cidr_ipv4 == null &&
      aws_vpc_security_group_ingress_rule.redis.from_port == 6379 &&
      aws_vpc_security_group_egress_rule.redis.to_port == 6379 &&
      alltrue([for rule in aws_vpc_security_group_egress_rule.endpoint_https :
        rule.ip_protocol == "tcp" && rule.from_port == 443 && rule.to_port == 443 && rule.cidr_ipv4 == null
      ])
    )
    error_message = "Database, cache and endpoint traffic must use their intended TCP ports without CIDR-wide security group access."
  }

  assert {
    condition = (
      toset(keys(aws_network_acl.private)) == toset(["workload", "data", "endpoint"]) &&
      alltrue(flatten([
        for tier, acl in aws_network_acl.private : [
          for rule in setunion(acl.ingress, acl.egress) :
          rule.protocol == "tcp" && (
            contains(flatten(values(local.subnet_cidrs)), rule.cidr_block) ||
            (tier == "workload" && rule.cidr_block == "0.0.0.0/0" &&
            contains(["443-443", "1024-65535"], "${rule.from_port}-${rule.to_port}"))
          )
        ]
      ])) &&
      toset([for rule in aws_network_acl.private["workload"].egress : rule.from_port]) == toset([443, 5432, 6379]) &&
      toset([for rule in aws_network_acl.private["data"].egress : "${rule.from_port}-${rule.to_port}"]) == toset(["1024-65535"]) &&
      toset([for rule in aws_network_acl.private["endpoint"].egress : "${rule.from_port}-${rule.to_port}"]) == toset(["1024-65535"])
    )
    error_message = "ACLs must restrict traffic by tier and allow ephemeral TCP return traffic."
  }

  assert {
    condition = (
      aws_vpc_endpoint.s3.vpc_endpoint_type == "Gateway" &&
      alltrue([for rule in aws_vpc_security_group_egress_rule.s3 :
        rule.ip_protocol == "tcp" && rule.from_port == 443 && rule.to_port == 443 && rule.cidr_ipv4 == null
      ]) &&
      alltrue([for service in ["kms", "secretsmanager", "sqs", "logs", "sts", "ecr.api", "ecr.dkr"] :
        aws_vpc_endpoint.services[service].vpc_endpoint_type == "Interface" &&
        aws_vpc_endpoint.services[service].private_dns_enabled
      ])
    )
    error_message = "Services must remain reachable through the S3 gateway and private interface endpoints."
  }

  assert {
    condition = (
      aws_elasticache_replication_group.cache.at_rest_encryption_enabled &&
      aws_elasticache_replication_group.cache.transit_encryption_enabled &&
      aws_elasticache_replication_group.cache.transit_encryption_mode == "required" &&
      aws_elasticache_replication_group.cache.user_group_ids == toset([aws_elasticache_user_group.cache.user_group_id]) &&
      aws_elasticache_user.app.authentication_mode[0].type == "iam" &&
      aws_elasticache_user.disabled_default.user_name == "default" &&
      startswith(aws_elasticache_user.disabled_default.access_string, "off ")
    )
    error_message = "Redis must require TLS and IAM authentication, with the anonymous default user disabled."
  }

  assert {
    condition = (
      aws_flow_log.reconciliation.traffic_type == "ALL" &&
      aws_flow_log.reconciliation.log_destination_type == "s3" &&
      aws_s3_bucket_public_access_block.flow_logs.block_public_policy &&
      aws_s3_bucket_public_access_block.flow_logs.restrict_public_buckets &&
      one(aws_s3_bucket_versioning.flow_logs.versioning_configuration).status == "Enabled" &&
      one(one(aws_s3_bucket_server_side_encryption_configuration.flow_logs.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"
    )
    error_message = "Accepted and rejected VPC traffic must be logged to private, versioned and encrypted S3 storage."
  }
}

run "export_lambda_accepts_private_network_inputs" {
  command = plan

  module {
    source = "../../modules/encryption"
  }

  variables {
    name                       = "lp-20000101-xx-payments"
    worker_instance_id         = "i-00000000000000000"
    cache_availability_zone    = "us-east-1a"
    database_subnet_ids        = ["subnet-00000000000000000", "subnet-00000000000000001"]
    database_is_public         = false
    database_security_group_id = "sg-00000000000000000"
    lambda_role_arn            = "arn:aws:iam::000000000000:role/mock-export-worker"
    worker_image_uri           = "000000000000.dkr.ecr.us-east-1.amazonaws.com/reconciliation:review"
    database_password          = "mock-plan-input-not-a-credential"
    export_worker_vpc = {
      subnet_ids         = ["subnet-00000000000000002", "subnet-00000000000000003"]
      security_group_ids = ["sg-00000000000000001"]
    }
  }

  assert {
    condition = (
      one(aws_lambda_function.export_worker.vpc_config).subnet_ids == toset(var.export_worker_vpc.subnet_ids) &&
      one(aws_lambda_function.export_worker.vpc_config).security_group_ids == toset(var.export_worker_vpc.security_group_ids)
    )
    error_message = "The export Lambda must attach to the supplied workload subnets and application security group."
  }
}
