resource "google_artifact_registry_repository" "agent_search" {
  count = var.create_artifact_registry ? 1 : 0

  project       = var.project_id
  location      = var.region
  repository_id = coalesce(var.artifact_registry_repository_id, var.service_name)
  format        = "DOCKER"

  depends_on = [google_project_service.apis["artifactregistry.googleapis.com"]]
}
