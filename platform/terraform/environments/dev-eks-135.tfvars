# Maintenance-window overlay for the EKS 1.35 control plane and managed add-on upgrade.
# Routine dev deploys stay on environments/dev.tfvars (1.34); during the approved window,
# plan with environments/dev.tfvars followed by this file:
#   terraform plan -var-file=environments/dev.tfvars -var-file=environments/dev-eks-135.tfvars
cluster_version        = "1.35"
coredns_version        = "v1.14.7-eksbuild.35"
kube_proxy_version     = "v1.35.3-eksbuild.69"
vpc_cni_version        = "v1.23.3-eksbuild.2"
ebs_csi_driver_version = "v1.68.1-eksbuild.1"
