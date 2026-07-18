output "service_url" {
  description = "Public HTTPS URL of the deployed Cloud Run service."
  value       = module.agent_search.service_uri
}

output "service_account_email" {
  description = "Email of the Cloud Run runtime service account."
  value       = module.agent_search.service_account_id.email
}

output "session_storage_bucket" {
  description = "GCS bucket used for session storage, if created."
  value       = local.session_storage_enabled ? google_storage_bucket.sessions[0].name : null
}
