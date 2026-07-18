locals {
  session_storage_enabled = var.session_storage_bucket_name != null
}

resource "google_storage_bucket" "sessions" {
  count = local.session_storage_enabled ? 1 : 0

  project                     = var.project_id
  name                        = var.session_storage_bucket_name
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = false

  depends_on = [google_project_service.apis["storage.googleapis.com"]]
}

resource "google_storage_bucket_iam_member" "sessions_access" {
  count = local.session_storage_enabled ? 1 : 0

  bucket = google_storage_bucket.sessions[0].name
  role   = "roles/storage.objectAdmin"
  member = module.agent_search.service_account_id.member
}
