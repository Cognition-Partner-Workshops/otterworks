mock_provider "aws" {}

mock_provider "aws" {
  alias = "us_east_2"
}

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

  assert {
    condition     = aws_guardduty_detector.otterworks_us_east_2.enable
    error_message = "The us-east-2 GuardDuty detector must be enabled."
  }

  assert {
    condition     = aws_guardduty_detector.otterworks_us_east_2.finding_publishing_frequency == "FIFTEEN_MINUTES"
    error_message = "Updated us-east-2 GuardDuty findings must be published every 15 minutes."
  }
}
