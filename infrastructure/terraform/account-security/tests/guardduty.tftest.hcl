mock_provider "aws" {}

variables {
  aws_account_id = "123456789012"
}

run "guardduty_enabled" {
  command = plan

  assert {
    condition     = aws_guardduty_detector.otterworks.enable
    error_message = "The regional GuardDuty detector must be enabled."
  }

  assert {
    condition     = aws_guardduty_detector.otterworks.finding_publishing_frequency == "FIFTEEN_MINUTES"
    error_message = "Updated GuardDuty findings must be published every 15 minutes."
  }
}
