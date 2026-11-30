variable "db_secret_arn" {
  description = "Complete Secrets Manager ARN for the export worker's application database credential."
  type        = string
  nullable    = false
}
