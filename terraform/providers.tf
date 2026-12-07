terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.0"
    }
  }
}

provider "aws" {
  region  = "ca-central-1"
  profile = "personal-login"

  default_tags {
    tags = {
      Project   = "blog-events"
      ManagedBy = "terraform"
      Owner     = "lalit"
    }
  }
}
