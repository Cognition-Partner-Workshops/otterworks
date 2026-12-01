terraform {
  required_version = ">= 1.11.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }

  backend "s3" {
    bucket               = "otterworks-terraform-state"
    key                  = "csec-20261129l/rls.tfstate"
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

locals {
  name     = "csec-20261129l-postgres"
  database = "cloud_control"
  roles    = toset(["fixture_migrator", "tenant_a", "tenant_b"])
}

data "aws_vpc" "fixture" {
  tags = {
    Name      = "csec-20261129l-fixture"
    run_token = "CSEC_20261129L"
  }
}

data "aws_subnets" "private" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.fixture.id]
  }
  filter {
    name   = "tag:Name"
    values = ["csec-20261129l-private-*"]
  }
  tags = { run_token = "CSEC_20261129L" }
}

resource "aws_db_subnet_group" "private" {
  name       = local.name
  subnet_ids = data.aws_subnets.private.ids
}

resource "aws_security_group" "postgres" {
  name        = local.name
  description = "Private Aurora fixture; Data API only"
  vpc_id      = data.aws_vpc.fixture.id
  tags        = { Name = local.name }
}

resource "aws_rds_cluster" "postgres" {
  cluster_identifier          = local.name
  engine                      = "aurora-postgresql"
  engine_version              = "17.9"
  database_name               = local.database
  master_username             = "fixture_admin"
  manage_master_user_password = true
  db_subnet_group_name        = aws_db_subnet_group.private.name
  vpc_security_group_ids      = [aws_security_group.postgres.id]
  storage_encrypted           = true
  enable_http_endpoint        = true
  deletion_protection         = false
  skip_final_snapshot         = true
  delete_automated_backups    = true

  serverlessv2_scaling_configuration {
    min_capacity = 0.5
    max_capacity = 2
  }
}

resource "aws_rds_cluster_instance" "writer" {
  identifier          = "${local.name}-writer"
  cluster_identifier  = aws_rds_cluster.postgres.id
  engine              = aws_rds_cluster.postgres.engine
  engine_version      = aws_rds_cluster.postgres.engine_version
  instance_class      = "db.serverless"
  publicly_accessible = false
}

resource "aws_secretsmanager_secret" "role" {
  for_each                = local.roles
  name                    = "csec-20261129l/${each.key}"
  recovery_window_in_days = 0
}

ephemeral "random_password" "role" {
  for_each = local.roles
  length   = 40
  special  = false
}

resource "aws_secretsmanager_secret_version" "role" {
  for_each                 = local.roles
  secret_id                = aws_secretsmanager_secret.role[each.key].id
  secret_string_wo_version = 1
  secret_string_wo = jsonencode({
    username = each.key
    password = ephemeral.random_password.role[each.key].result
  })
}

resource "terraform_data" "seed" {
  triggers_replace = {
    writer      = aws_rds_cluster_instance.writer.arn
    passwords   = [for version in aws_secretsmanager_secret_version.role : version.version_id]
    seed_source = filesha256("${path.module}/../../../rls/seed.sql")
    seed_runner = filesha256("${path.module}/seed.py")
  }

  provisioner "local-exec" {
    command = "python3 ./seed.py"
    environment = {
      CLUSTER_ARN   = aws_rds_cluster.postgres.arn
      DATABASE_NAME = local.database
      MASTER_SECRET = aws_rds_cluster.postgres.master_user_secret[0].secret_arn
      ROLE_SECRETS  = jsonencode({ for name, secret in aws_secretsmanager_secret.role : name => secret.arn })
      DATABASE_SG   = aws_security_group.postgres.id
      RUN_TOKEN     = "CSEC_20261129L"
      EXPIRES       = "2026-12-02T17:00:00Z"
    }
  }
}

resource "terraform_data" "tenant_isolation" {
  triggers_replace = {
    seed      = terraform_data.seed.id
    migration = filesha256("${path.module}/tenant_isolation.sql")
  }

  provisioner "local-exec" {
    quiet   = true
    command = <<-EOT
      aws rds-data execute-statement --region us-east-1 --resource-arn "$CLUSTER_ARN" \
        --secret-arn "$MIGRATOR_SECRET" --database "$DATABASE_NAME" --sql file://tenant_isolation.sql
    EOT
    environment = {
      CLUSTER_ARN     = aws_rds_cluster.postgres.arn
      MIGRATOR_SECRET = aws_secretsmanager_secret.role["fixture_migrator"].arn
      DATABASE_NAME   = local.database
    }
  }
}

output "postgres" {
  value = {
    cluster_arn   = aws_rds_cluster.postgres.arn
    instance_arn  = aws_rds_cluster_instance.writer.arn
    endpoint      = aws_rds_cluster.postgres.endpoint
    db_subnet_arn = aws_db_subnet_group.private.arn
    sg_arn        = aws_security_group.postgres.arn
    master_secret = aws_rds_cluster.postgres.master_user_secret[0].secret_arn
    role_secrets  = { for name, secret in aws_secretsmanager_secret.role : name => secret.arn }
  }
}
