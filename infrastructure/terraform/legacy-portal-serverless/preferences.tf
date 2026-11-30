variable "deploy_preferences_lambda" {
  description = "Deploy the preferences Lambda and private parity REST API after the Java baseline."
  type        = bool
  default     = false
}

variable "preferences_jar_path" {
  description = "Absolute path to the packaged preferences Lambda artifact."
  type        = string
  default     = ""
}

variable "preferences_database_name" {
  description = "Dedicated database for preferences Lambda parity, separate from the Java baseline."
  type        = string
  default     = ""
}

locals {
  preferences_private_run = var.private && !contains(keys(var.contexts), "preferences")
}

module "preferences" {
  count  = var.deploy_preferences_lambda && local.preferences_private_run ? 1 : 0
  source = "./preferences"

  name              = "${local.name}-preferences"
  jar_path          = var.preferences_jar_path
  database_name     = var.preferences_database_name
  cluster_arn       = aws_rds_cluster.this.arn
  database_secret   = aws_secretsmanager_secret.db.arn
  region            = var.region
  vpc_id            = try(aws_vpc.run[0].id, null)
  subnet_ids        = aws_subnet.run[*].id
  endpoint_group_id = try(aws_security_group.endpoints[0].id, null)
  memory_size       = var.lambda_memory_mb
  log_retention     = var.log_retention_days
  caller_role_arn   = "${local.arn_scope}:iam::${local.account}:role/lp-ec2-${trimprefix(var.run_token, "lp-")}-instance"
}

output "preferences_private_api" {
  description = "Private preferences replay endpoint and evidence metadata."
  value       = one(module.preferences[*].endpoint)

  precondition {
    condition     = !var.deploy_preferences_lambda || (local.preferences_private_run && var.preferences_database_name != aws_rds_cluster.this.database_name)
    error_message = "Preferences parity requires private mode, a dedicated database and no placeholder preferences context."
  }
}
