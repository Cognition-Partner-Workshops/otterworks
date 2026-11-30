resource "aws_sqs_queue" "reconciliation" {
  name              = local.queue_name
  kms_master_key_id = aws_kms_key.operations.arn
}

resource "aws_sns_topic" "events" {
  name              = local.topic_name
  kms_master_key_id = aws_kms_key.operations.arn
}
