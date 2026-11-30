mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }
}

mock_provider "tls" {}

variables {
  project            = "otterworks"
  environment        = "dev"
  cluster_name       = "otterworks-test"
  public_subnet_ids  = ["subnet-0123456789abcdef0", "subnet-0123456789abcdef1"]
  private_subnet_ids = ["subnet-0123456789abcdef2", "subnet-0123456789abcdef3"]
  node_subnet_ids    = ["subnet-0123456789abcdef0", "subnet-0123456789abcdef1"]
  enable_karpenter   = false
}

run "disabled_by_default" {
  command = plan

  module {
    source = "./modules/eks"
  }

  assert {
    condition     = length(aws_eks_node_group.finops_demo) == 0
    error_message = "FinOps node groups must stay disabled by default."
  }
}

run "stage_arm64_without_removing_x86" {
  command = plan

  module {
    source = "./modules/eks"
  }

  variables {
    enable_finops_demo_node_groups = true
  }

  assert {
    condition = (
      aws_eks_node_group.finops_demo["finops-api-x86-ng"].ami_type == "AL2023_x86_64_STANDARD" &&
      length(aws_eks_node_group.finops_demo["finops-api-x86-ng"].taint) == 1 &&
      aws_eks_node_group.finops_demo["finops-api-arm64-ng"].ami_type == "AL2023_ARM_64_STANDARD" &&
      anytrue([
        for taint in aws_eks_node_group.finops_demo["finops-api-arm64-ng"].taint :
        taint.key == "kubernetes.io/arch" && taint.value == "arm64" && taint.effect == "NO_SCHEDULE"
      ])
    )
    error_message = "Staging must preserve x86 and prevent legacy pods from landing on ARM."
  }
}

run "retire_x86_after_cutover" {
  command = plan

  module {
    source = "./modules/eks"
  }

  variables {
    enable_finops_demo_node_groups = true
    finops_api_retire_x86          = true
  }

  assert {
    condition = (
      !contains(keys(aws_eks_node_group.finops_demo), "finops-api-x86-ng") &&
      one(aws_eks_node_group.finops_demo["finops-api-arm64-ng"].taint).key == "finops-group"
    )
    error_message = "Retirement must remove x86 and the staging taint without removing ARM."
  }
}
