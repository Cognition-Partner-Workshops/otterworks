# Self-contained maintenance-window overlay for the EKS 1.35 AL2023 managed node group rollout.
# Pass after environments/dev.tfvars during the approved window:
#   terraform plan -var-file=environments/dev.tfvars -var-file=environments/dev-eks-135-nodes.tfvars -target=module.eks
# Corresponding SSM AMI: ami-0d4c5f36cb9ec8fdf (SSM parameter version 42)
cluster_version      = "1.35"
node_release_version = "1.35.9-20261119"
