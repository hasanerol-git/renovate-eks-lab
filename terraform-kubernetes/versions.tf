terraform {
  required_version = ">= 1.10.0"

  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.0"
    }
  }

  backend "s3" {
    bucket       = "renovate-eks-tfstate-143898400191"
    key          = "eks-lab/kubernetes/terraform.tfstate"
    region       = "eu-west-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "helm" {
  kubernetes = {
    host = data.terraform_remote_state.infrastructure.outputs.cluster_endpoint

    cluster_ca_certificate = base64decode(
      data.terraform_remote_state.infrastructure.outputs.cluster_ca_certificate
    )

    exec = {
      api_version = "client.authentication.k8s.io/v1beta1"
      command     = "aws"

      args = [
        "eks",
        "get-token",
        "--cluster-name",
        data.terraform_remote_state.infrastructure.outputs.cluster_name,
        "--region",
        "eu-west-1"
      ]
    }
  }
}