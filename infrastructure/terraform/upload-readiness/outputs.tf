output "upload_bucket" {
  value = aws_s3_bucket.uploads.id
}

output "upload_bucket_arn" {
  value = aws_s3_bucket.uploads.arn
}

output "queue_url" {
  value = aws_sqs_queue.readiness.url
}

output "queue_arn" {
  value = aws_sqs_queue.readiness.arn
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.url
}

output "dlq_arn" {
  value = aws_sqs_queue.dlq.arn
}

output "lambda_name" {
  value = aws_lambda_function.processor.function_name
}

output "lambda_arn" {
  value = aws_lambda_function.processor.arn
}

output "lambda_role_arn" {
  value = aws_iam_role.processor.arn
}

output "file_service_role_arn" {
  value = aws_iam_role.file_service.arn
}

output "log_group" {
  value = aws_cloudwatch_log_group.processor.name
}

output "log_group_arn" {
  value = aws_cloudwatch_log_group.processor.arn
}

output "dlq_alarm" {
  value = aws_cloudwatch_metric_alarm.dlq.alarm_name
}

output "dlq_alarm_arn" {
  value = aws_cloudwatch_metric_alarm.dlq.arn
}

output "event_source_mapping_arn" {
  value = aws_lambda_event_source_mapping.readiness.arn
}
