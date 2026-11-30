resource "aws_sqs_queue" "reconciliation" {
  name                    = "${var.name}-reconciliation"
  sqs_managed_sse_enabled = true
}

resource "aws_sns_topic" "events" {
  name              = "${var.name}-events"
  kms_master_key_id = "alias/aws/sns"
}
