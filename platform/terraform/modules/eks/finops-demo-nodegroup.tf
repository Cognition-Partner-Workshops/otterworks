# --- FinOps demo node group (off by default) ---
# Dedicated, tainted group for the finops-eks-demo namespace. Rightsized from
# 2 x m6i.2xlarge to 2 x m6i.large after the finops-eks-20261130-low-cpu alarm;
# see demos/finops/evidence/eks-rightsize-FINOPS_EKS_20261130.md. It never
# touches the shared "default" group.

resource "aws_eks_node_group" "finops_demo" {
  count = var.enable_finops_demo_node_group ? 1 : 0

  cluster_name    = aws_eks_cluster.main.name
  node_group_name = var.finops_demo_node_group_name
  node_role_arn   = aws_iam_role.node_group.arn
  subnet_ids      = var.node_subnet_ids

  ami_type       = "AL2023_x86_64_STANDARD"
  instance_types = var.finops_demo_instance_types
  capacity_type  = var.finops_demo_capacity_type
  disk_size      = 20

  scaling_config {
    desired_size = var.finops_demo_desired_size
    min_size     = var.finops_demo_min_size
    max_size     = var.finops_demo_max_size
  }

  update_config {
    max_unavailable = 1
  }

  labels = {
    "finops-demo" = "true"
  }

  taint {
    key    = "finops-demo"
    value  = "true"
    effect = "NO_SCHEDULE"
  }

  tags = merge(local.common_tags, var.finops_demo_tags, {
    Component = "finops-eks-demo"
  })

  depends_on = [
    aws_iam_role_policy_attachment.node_worker,
    aws_iam_role_policy_attachment.node_cni,
    aws_iam_role_policy_attachment.node_ecr,
  ]
}
