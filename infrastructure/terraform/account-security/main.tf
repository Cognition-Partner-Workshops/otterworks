terraform {
  required_version = ">= 1.7.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.40"
    }
  }

  backend "s3" {
    bucket = "otterworks-terraform-state"
    key    = "otterworks/account-security/terraform.tfstate"
    region = "us-east-1"
  }
}

variable "aws_account_id" {
  description = "Approved AWS account ID for OtterWorks security controls."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "aws_account_id must be a 12-digit AWS account ID."
  }
}

locals {
  tags = {
    Project   = "otterworks"
    ManagedBy = "terraform"
    Layer     = "account-security"
    creator   = "partner-workshops"
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.aws_account_id]

  default_tags {
    tags = local.tags
  }
}

provider "aws" {
  alias               = "us_east_2"
  region              = "us-east-2"
  allowed_account_ids = [var.aws_account_id]

  default_tags {
    tags = local.tags
  }
}

resource "aws_guardduty_detector" "otterworks" {
  enable                       = true
  finding_publishing_frequency = "FIFTEEN_MINUTES"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_guardduty_detector" "otterworks_us_east_2" {
  provider = aws.us_east_2

  enable                       = true
  finding_publishing_frequency = "FIFTEEN_MINUTES"

  lifecycle {
    prevent_destroy = true
  }
}
