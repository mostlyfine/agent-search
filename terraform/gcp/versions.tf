terraform {
  required_version = ">= 1.7"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }

  # Bucket/prefix are supplied at `terraform init -backend-config=backend.hcl`
  # time so no project-specific state location is hardcoded here.
  backend "gcs" {}
}
