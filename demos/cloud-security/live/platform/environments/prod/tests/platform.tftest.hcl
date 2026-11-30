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

variables {
  run_token         = "lp-20000101-xx"
  started_at        = "2000-01-01T00:00:00Z"
  worker_ami        = "ami-00000000000000000"
  worker_image_uri  = "000000000000.dkr.ecr.us-east-1.amazonaws.com/reconciliation:review"
  oidc_provider_arn = "arn:aws:iam::000000000000:oidc-provider/issuer.example.invalid"
  oidc_issuer       = "issuer.example.invalid"
  database_password = "mock-plan-input-not-a-credential"
}

run "production_topology_plans" {
  command = plan

  assert {
    condition     = module.network.database_is_public == false
    error_message = "Production root must wire database_is_public = false."
  }

  assert {
    condition     = module.network.service_paths.s3 == "vpc-gateway-endpoint" && module.network.service_paths.kms == "vpc-interface-endpoint"
    error_message = "Production root must use private VPC endpoints for S3 and KMS."
  }
}

run "networking_hardening" {
  command = plan

  module {
    source = "../../modules/network"
  }

  variables {
    name               = "lp-20000101-xx-payments"
    vpc_cidr           = "10.72.0.0/16"
    worker_ami         = "ami-00000000000000000"
    availability_zones = ["us-east-1a", "us-east-1b"]
  }

  assert {
    condition     = alltrue([for s in aws_subnet.private : s.map_public_ip_on_launch == false])
    error_message = "All workload subnets must be private with map_public_ip_on_launch = false."
  }

  assert {
    condition     = aws_instance.worker.associate_public_ip_address == false && aws_instance.operations.associate_public_ip_address == false
    error_message = "Worker and operations hosts must not receive public IP addresses."
  }

  assert {
    condition     = aws_instance.worker.iam_instance_profile != null && aws_instance.operations.iam_instance_profile != null
    error_message = "Worker and operations hosts must attach an SSM instance profile for audited device management."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.postgres.cidr_ipv4 == null && aws_vpc_security_group_ingress_rule.postgres.from_port == 5432 && aws_vpc_security_group_ingress_rule.postgres.to_port == 5432
    error_message = "PostgreSQL ingress must reference the worker security group rather than a CIDR block."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.redis.cidr_ipv4 == null && aws_vpc_security_group_ingress_rule.redis.from_port == 6379 && aws_vpc_security_group_ingress_rule.redis.to_port == 6379
    error_message = "Redis ingress must reference the app security group rather than a CIDR block."
  }

  assert {
    condition = (
      aws_vpc_security_group_egress_rule.worker_postgres.ip_protocol == "tcp" &&
      aws_vpc_security_group_egress_rule.worker_postgres.cidr_ipv4 == null &&
      aws_vpc_security_group_egress_rule.worker_vpc_endpoints.ip_protocol == "tcp" &&
      aws_vpc_security_group_egress_rule.worker_vpc_endpoints.cidr_ipv4 == null &&
      aws_vpc_security_group_egress_rule.worker_s3_endpoint.ip_protocol == "tcp" &&
      aws_vpc_security_group_egress_rule.worker_s3_endpoint.cidr_ipv4 == null
    )
    error_message = "Worker egress must be scoped to PostgreSQL, VPC interface endpoints, and the S3 prefix list without 0.0.0.0/0."
  }

  assert {
    condition = (
      alltrue([for r in aws_network_acl.private.ingress : !(r.protocol == "-1" && r.cidr_block == "0.0.0.0/0")]) &&
      alltrue([for r in aws_network_acl.private.egress : !(r.protocol == "-1" && r.cidr_block == "0.0.0.0/0")]) &&
      anytrue([for r in aws_network_acl.private.ingress : r.action == "deny" && r.from_port == 22 && r.to_port == 22 && r.cidr_block == "0.0.0.0/0"]) &&
      anytrue([for r in aws_network_acl.private.ingress : r.action == "deny" && r.from_port == 3389 && r.to_port == 3389 && r.cidr_block == "0.0.0.0/0"]) &&
      anytrue([for r in aws_network_acl.private.ingress : r.action == "deny" && r.from_port == 5432 && r.to_port == 5432 && r.cidr_block == "0.0.0.0/0"])
    )
    error_message = "Network ACL must not allow all protocols from/to 0.0.0.0/0 and must explicitly deny inbound SSH, RDP, and external PostgreSQL."
  }

  assert {
    condition = (
      aws_vpc_endpoint.s3.vpc_endpoint_type == "Gateway" &&
      aws_vpc_endpoint.s3.service_name == "com.amazonaws.us-east-1.s3" &&
      aws_vpc_endpoint.kms.vpc_endpoint_type == "Interface" &&
      aws_vpc_endpoint.kms.service_name == "com.amazonaws.us-east-1.kms" &&
      aws_vpc_endpoint.kms.private_dns_enabled == true &&
      length(aws_vpc_endpoint.ssm) == 3
    )
    error_message = "VPC must provide private Gateway S3, Interface KMS, and SSM Interface endpoints."
  }

  assert {
    condition = (
      aws_flow_log.reconciliation.traffic_type == "ALL" &&
      aws_flow_log.reconciliation.log_destination_type == "cloud-watch-logs" &&
      aws_cloudwatch_log_group.vpc_flow_logs.retention_in_days == 365 &&
      aws_kms_key.flow_logs.enable_key_rotation == true
    )
    error_message = "VPC flow logs must capture ALL traffic into a retained KMS-encrypted CloudWatch log group."
  }
}
