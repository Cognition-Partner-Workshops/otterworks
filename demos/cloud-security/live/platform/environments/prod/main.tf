terraform {
  required_version = ">= 1.9.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.74.0"
    }
  }

  backend "s3" {
    bucket              = "example-reconciliation-platform-state"
    key                 = "payment-platform/prod/terraform.tfstate"
    region              = "us-east-1"
    encrypt             = true
    use_lockfile        = true
    allowed_account_ids = ["000000000000"]
  }
}

variable "run_token" {
  type = string

  validation {
    condition     = can(regex("^lp-[0-9]{8}-[a-z]{2}$", var.run_token))
    error_message = "Use a run token in lp-YYYYMMDD-xx form."
  }
}

variable "started_at" { type = string }
variable "worker_ami" { type = string }
variable "worker_image_uri" { type = string }
variable "oidc_provider_arn" { type = string }
variable "oidc_issuer" { type = string }
variable "iam_access_bindings" {
  description = "Deployment-owned IAM bindings. Supply all values to enable the ECS, reconciliation S3, batch KMS, and database secret grants; omit only for a topology-only plan."
  type = object({
    ecs_cluster_arn         = string
    ecs_task_definition_arn = string
    ingest_ecs_role_arn     = string
    batch_ecs_role_arn      = string
    exports_prefix          = string
    reconciliation_key_arn  = string
    database_secret_arn     = string
  })
  default = null
}

variable "database_password" {
  type      = string
  sensitive = true
}

locals {
  name = "${var.run_token}-payments"
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["000000000000"]

  default_tags {
    tags = {
      Environment = "production"
      Workload    = "payment-reconciliation"
      run_token   = var.run_token
      Expires     = timeadd(var.started_at, "4h")
    }
  }
}

module "iam" {
  source            = "../../modules/iam"
  name              = local.name
  oidc_provider_arn = var.oidc_provider_arn
  oidc_issuer       = var.oidc_issuer
  github_subject    = "repo:Cognition-Partner-Workshops/otterworks:ref:refs/heads/demo-cloud-security"
  worker_function   = "${local.name}-export-worker"
  worker_log_group  = "/aws/lambda/${local.name}-export-worker"
  worker_queue      = "${local.name}-reconciliation"
  exports_bucket    = "${local.name}-reconciliation-exports"
  access_bindings   = var.iam_access_bindings
}

module "network" {
  source             = "../../modules/network"
  name               = local.name
  vpc_cidr           = "10.72.0.0/16"
  worker_ami         = var.worker_ami
  availability_zones = ["us-east-1a", "us-east-1b"]
}

module "encryption" {
  source                     = "../../modules/encryption"
  name                       = local.name
  worker_instance_id         = module.network.writer_instance_id
  cache_availability_zone    = "us-east-1a"
  database_subnet_ids        = module.network.database_subnet_ids
  database_is_public         = module.network.database_is_public
  database_security_group_id = module.network.database_security_group_id
  lambda_role_arn            = module.iam.lambda_role_arn
  worker_image_uri           = var.worker_image_uri
  database_password          = var.database_password
}
