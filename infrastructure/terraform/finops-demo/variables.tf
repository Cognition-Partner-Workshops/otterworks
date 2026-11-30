variable "region" {
  type    = string
  default = "us-east-1"
}

variable "run_token" {
  type    = string
  default = ""
}

variable "expires" {
  type    = string
  default = ""
}

variable "enable_idle_resources" {
  description = "Create the idle EBS volumes, NAT gateway and database used by the FinOps idle-cleanup demo"
  type        = bool
  default     = false
}

variable "enable_s3_archive" {
  description = "Create the S3 archive bucket used by the FinOps storage demo"
  type        = bool
  default     = false
}
