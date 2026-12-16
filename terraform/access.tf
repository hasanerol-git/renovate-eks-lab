resource "aws_eks_access_entry" "github_terraform_plan" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = "arn:aws:iam::143898400191:role/Terraformplan"
  type          = "STANDARD"
}

resource "aws_eks_access_entry" "github_terraform_apply" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = "arn:aws:iam::143898400191:role/terraformapply"
  type          = "STANDARD"
}

resource "aws_eks_access_policy_association" "github_terraform_plan" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_eks_access_entry.github_terraform_plan.principal_arn

  policy_arn = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSViewPolicy"

  access_scope {
    type = "cluster"
  }
}

resource "aws_eks_access_policy_association" "github_terraform_apply" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_eks_access_entry.github_terraform_apply.principal_arn

  policy_arn = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }
}

resource "aws_eks_access_policy_association" "github_terraform_plan_helm" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_eks_access_entry.github_terraform_plan.principal_arn

  policy_arn = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSAdminViewPolicy"

  access_scope {
    type       = "namespace"
    namespaces = ["argocd"]
  }
}

