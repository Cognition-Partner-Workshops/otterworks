variable "run_token" {
  type        = string
  description = "Prefix and ownership tag for this upload-readiness run."
  default     = "lp-20261130-ur"
}

variable "expires" {
  type        = string
  description = "RFC3339 expiration time for the run."
  default     = "2026-12-03T20:00:00Z"
}
