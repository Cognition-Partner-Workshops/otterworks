mock_provider "aws" {
  override_data {
    target = data.aws_security_group.database
    values = { id = "sg-00000000000000001" }
  }

  override_data {
    target = data.aws_security_group.application
    values = { id = "sg-00000000000000002" }
  }

  override_data {
    target = data.aws_security_group.maintenance
    values = { id = "sg-00000000000000003" }
  }

  override_resource {
    target = aws_vpc_security_group_ingress_rule.application_database
    values = { id = "sgr-00000000000000000", security_group_rule_id = "sgr-00000000000000000" }
  }

  override_resource {
    target = aws_vpc_security_group_ingress_rule.maintenance_database
    values = { id = "sgr-00000000000000001", security_group_rule_id = "sgr-00000000000000001" }
  }
}

variables {
  account_id                  = "000000000000"
  name_prefix                 = "example-network"
  fixture_tags                = { run_token = "EXAMPLE", Expires = "2000-01-01T00:00:00Z", CsecFixture = "network" }
  application_ingress_rule_id = "sgr-00000000000000000"
  maintenance_ingress_rule_id = "sgr-00000000000000001"
}

run "only_application_reaches_database" {
  command = plan

  assert {
    condition     = aws_vpc_security_group_ingress_rule.application_database.referenced_security_group_id == "sg-00000000000000002"
    error_message = "The application workload must keep PostgreSQL ingress."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.application_database.security_group_id == "sg-00000000000000001"
    error_message = "The application rule must stay on the database security group."
  }

  assert {
    condition = (
      aws_vpc_security_group_ingress_rule.application_database.from_port == 5432 &&
      aws_vpc_security_group_ingress_rule.application_database.to_port == 5432 &&
      aws_vpc_security_group_ingress_rule.application_database.ip_protocol == "tcp"
    )
    error_message = "The application rule must allow only TCP 5432."
  }
}
