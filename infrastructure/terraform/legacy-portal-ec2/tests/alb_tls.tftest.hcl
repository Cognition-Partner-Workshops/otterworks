mock_provider "aws" {
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }

  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }

  mock_data "aws_subnets" {
    defaults = { ids = ["subnet-00000000000000001", "subnet-00000000000000002"] }
  }
}

variables {
  run_token = "lp-ec2-20261006-tf"
  jar_path  = "versions.tf"
}

run "alb_serves_tls_only" {
  command = plan

  assert {
    condition     = aws_lb_listener.https.port == 443 && aws_lb_listener.https.protocol == "HTTPS"
    error_message = "The ALB must terminate TLS on 443."
  }

  assert {
    condition     = aws_lb_listener.https.ssl_policy == "ELBSecurityPolicy-TLS13-1-3-PQ-2025-09"
    error_message = "The HTTPS listener must use the TLS 1.3-only post-quantum policy."
  }

  assert {
    condition     = aws_acm_certificate.this.key_algorithm == "EC_secp384r1"
    error_message = "The certificate key must be ECDSA P-384."
  }

  assert {
    condition = (
      aws_lb_listener.http.default_action[0].type == "redirect" &&
      aws_lb_listener.http.default_action[0].redirect[0].protocol == "HTTPS" &&
      aws_lb_listener.http.default_action[0].redirect[0].host == "lp-ec2-20261006-tf.otterworks.app" &&
      aws_lb_listener.http.default_action[0].redirect[0].status_code == "HTTP_301"
    )
    error_message = "Port 80 must only redirect to HTTPS, never forward to the app."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.alb_https.from_port == 443
    error_message = "The ALB security group must admit 443."
  }

  assert {
    condition     = output.base_url == "https://lp-ec2-20261006-tf.otterworks.app"
    error_message = "base_url must be the HTTPS URL."
  }
}
