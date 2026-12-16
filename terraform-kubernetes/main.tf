data "terraform_remote_state" "infrastructure" {
  backend = "s3"

  config = {
    bucket = "renovate-eks-tfstate-143898400191"
    key    = "eks-lab/terraform.tfstate"
    region = "eu-west-1"
  }
}