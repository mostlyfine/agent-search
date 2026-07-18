locals {
  required_apis = toset([
    "run.googleapis.com",
    "iam.googleapis.com",
    "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "storage.googleapis.com",
  ])
}

resource "google_project_service" "apis" {
  for_each = var.enable_apis ? local.required_apis : []

  project = var.project_id
  service = each.value

  disable_on_destroy         = false
  disable_dependent_services = false
}
