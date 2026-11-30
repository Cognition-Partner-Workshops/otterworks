# Maintenance-window overlay for the EKS 1.35 AL2023 managed node group rollout.
# Goes alongside environments/dev.tfvars and environments/dev-eks-135.tfvars during the approved window:
#   terraform plan -var-file=environments/dev.tfvars -var-file=environments/dev-eks-135.tfvars -var-file=environments/dev-eks-135-nodes.tfvars
# Corresponding SSM AMI: ami-0d4c5f36cb9ec8fdf (SSM parameter version 42)
node_release_version = "1.35.9-20261119"
