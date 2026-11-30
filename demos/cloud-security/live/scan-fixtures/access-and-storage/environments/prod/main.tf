terraform {
  required_version = ">= 1.9.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  backend "local" {
    path = "reconciliation-review.tfstate"
  }
}

variable "worker_ami" {
  type = string
}

variable "run_token" {
  type = string
}

variable "operator_ssh_cidr" {
  type = string
}

variable "started_at" {
  type = string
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

module "reconciliation" {
  source            = "../.."
  availability_zone = "us-east-1a"
  worker_ami        = var.worker_ami
  run_token         = var.run_token
  operator_ssh_cidr = var.operator_ssh_cidr
}
