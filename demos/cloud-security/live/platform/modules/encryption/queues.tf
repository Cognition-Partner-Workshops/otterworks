resource "aws_sqs_queue" "reconciliation" {
  name                              = "${var.name}-reconciliation"
  kms_master_key_id                 = aws_kms_key.reconciliation.arn
  kms_data_key_reuse_period_seconds = 300
}

resource "aws_sns_topic" "events" {
  name              = "${var.name}-events"
  kms_master_key_id = aws_kms_key.reconciliation.arn
}
