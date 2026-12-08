# Known-bad fixture for ./check.sh --selftest. Never applied.
resource "aws_sqs_queue" "plain" {
  name = "policy-fixture-plain"
}

resource "aws_sns_topic" "plain" {
  name = "policy-fixture-plain"
}

resource "aws_dynamodb_table" "plain" { # nosemgrep: terraform.aws.security.aws-dynamodb-table-unencrypted.aws-dynamodb-table-unencrypted
  name         = "policy-fixture-plain"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }
}

resource "aws_s3_bucket" "plain" {
  bucket = "policy-fixture-plain"
}

resource "aws_cloudwatch_log_group" "plain" { # nosemgrep: terraform.aws.security.aws-cloudwatch-log-group-unencrypted.aws-cloudwatch-log-group-unencrypted
  name              = "/policy-fixture/plain"
  retention_in_days = 7
}
