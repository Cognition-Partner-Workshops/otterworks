resource "aws_sqs_queue" "reconciliation" {
  name                    = "${var.name}-reconciliation"
  sqs_managed_sse_enabled = false
}

resource "aws_sns_topic" "events" {
  name = "${var.name}-events"
}
