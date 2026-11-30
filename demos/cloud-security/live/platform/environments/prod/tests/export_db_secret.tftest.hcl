mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }

  mock_data "aws_partition" {
    defaults = { partition = "aws", dns_suffix = "amazonaws.com" }
  }

  mock_data "aws_region" {
    defaults = { region = "us-east-1" }
  }
}

variables {
  name                       = "lp-20000101-xx-payments"
  worker_instance_id         = "i-00000000000000000"
  cache_availability_zone    = "us-east-1a"
  database_subnet_ids        = ["subnet-00000000000000000", "subnet-00000000000000001"]
  database_is_public         = false
  database_security_group_id = "sg-00000000000000000"
  lambda_role_arn            = "arn:aws:iam::000000000000:role/mock-workloads/mock-payment-worker"
  worker_image_uri           = "000000000000.dkr.ecr.us-east-1.amazonaws.com/reconciliation:review"
  database_password          = "mock-plan-input-not-a-credential"
  db_secret_arn              = "arn:aws:secretsmanager:us-east-1:000000000000:secret:mock-export-db-Ab1234"
}

run "export_worker_uses_only_the_app_secret" {
  command = plan

  module {
    source = "../../modules/encryption"
  }

  override_resource {
    target          = aws_db_instance.reconciliation
    override_during = plan
    values          = { address = "mock-db.example.invalid" }
  }

  override_resource {
    target          = aws_sqs_queue.reconciliation
    override_during = plan
    values          = { url = "https://sqs.us-east-1.amazonaws.com/000000000000/mock-reconciliation" }
  }

  assert {
    condition = tomap(one(aws_lambda_function.export_worker.environment).variables) == tomap({
      DB_HOST       = aws_db_instance.reconciliation.address
      DB_SECRET_ARN = var.db_secret_arn
      QUEUE_URL     = aws_sqs_queue.reconciliation.url
    })
    error_message = "The worker must receive only the database host, app secret ARN and queue URL, never a plaintext password."
  }

  assert {
    condition = (
      aws_lambda_function.export_worker.role == var.lambda_role_arn &&
      aws_iam_role_policy.export_worker_db_secret.role == "mock-payment-worker" &&
      jsondecode(aws_iam_role_policy.export_worker_db_secret.policy) == jsondecode(jsonencode({
        Version = "2012-10-17"
        Statement = [{
          Effect   = "Allow"
          Action   = "secretsmanager:GetSecretValue"
          Resource = var.db_secret_arn
        }]
      }))
    )
    error_message = "The existing Lambda role must get only GetSecretValue on the one app secret, not the partner secret or a wildcard."
  }
}

run "rejects_wildcard_secret" {
  command = plan

  module {
    source = "../../modules/encryption"
  }

  variables {
    db_secret_arn = "arn:aws:secretsmanager:us-east-1:000000000000:secret:mock-*/export-db-Ab1234"
  }

  expect_failures = [var.db_secret_arn]
}

run "rejects_non_secrets_manager_arn" {
  command = plan

  module {
    source = "../../modules/encryption"
  }

  variables {
    db_secret_arn = "arn:aws:ssm:us-east-1:000000000000:secret:mock-export-db-Ab1234"
  }

  expect_failures = [var.db_secret_arn]
}
