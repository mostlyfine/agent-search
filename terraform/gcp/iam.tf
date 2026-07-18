# The official cloud-run module does not grant Secret Manager access to the
# service account for secrets referenced in env_secret_vars, so it is granted
# explicitly here, for every secret in local.secret_ids (defined in main.tf).

resource "google_secret_manager_secret_iam_member" "secret_access" {
  for_each = local.secret_ids

  secret_id = each.value
  role      = "roles/secretmanager.secretAccessor"
  member    = module.agent_search.service_account_id.member
}
