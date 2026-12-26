terraform {
  required_version = ">= 1.10"
  # Same bucket as the other stacks, its own key. The bucket name is supplied with
  # terraform init -backend-config="bucket=<bucket name>" (TF_STATE_BUCKET in the pipeline).
  backend "s3" {
    key          = "auth-lambda/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
  # "~> X.Y.0" accepts patch releases only; .terraform.lock.hcl records the exact version and checksums.
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.69.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7.0"
    }
  }
}
