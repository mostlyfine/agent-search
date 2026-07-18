locals {
  # The Vertex-AI-vs-API-key choice determines both which secret is needed
  # and which project role the runtime service account needs; kept as a
  # single branch point so it isn't re-decided independently in iam.tf.
  conditional_secret_ids = var.use_vertex_ai ? {} : {
    GOOGLE_API_KEY = var.google_api_key_secret_id
  }

  # Canonical map of env var name -> Secret Manager secret ID. Both the
  # container's env_secret_vars (below) and the accessor grants in iam.tf
  # are derived from this single map.
  secret_ids = merge(
    {
      GITHUB_TOKEN     = var.github_token_secret_id
      SLACK_USER_TOKEN = var.slack_user_token_secret_id
      SLACK_BOT_TOKEN  = var.slack_bot_token_secret_id
    },
    local.conditional_secret_ids
  )

  llm_service_account_roles = var.use_vertex_ai ? ["roles/aiplatform.user"] : []

  # SESSION_GCS_BUCKET holds the bucket name itself, not a secret, so it's a
  # plain env var (mirrors shared/sessions.py::build_session_service reading
  # os.environ[config.gcs_bucket_env]).
  session_env_vars = local.session_storage_enabled ? {
    config__session__backend        = "gcs"
    config__session__gcs_bucket_env = "SESSION_GCS_BUCKET"
    config__session__gcs_prefix     = var.session_gcs_prefix
    SESSION_GCS_BUCKET              = var.session_storage_bucket_name
  } : {}
}

module "agent_search" {
  source  = "GoogleCloudPlatform/cloud-run/google//modules/v2"
  version = "~> 0.32"

  project_id   = var.project_id
  service_name = var.service_name
  location     = var.region
  ingress      = "INGRESS_TRAFFIC_ALL"

  containers = [{
    container_image = var.image

    # docker/Dockerfile.all-in-one already bakes in the localhost-based
    # config__agent_team__host / config__agents__slack__* overrides needed
    # for the three supervisord-managed processes to reach each other inside
    # this single container, so they are not repeated here.
    env_vars = merge(
      {
        config__llm__use_vertex_ai          = tostring(var.use_vertex_ai)
        config__llm__model                  = var.llm_model
        config__interfaces__slack_bot__mode = "http"
      },
      local.session_env_vars
    )

    env_secret_vars = {
      for name, secret_id in local.secret_ids : name => { secret = secret_id, version = "latest" }
    }

    ports = {
      container_port = var.port
    }

    resources = {
      limits = {
        cpu    = var.cpu
        memory = var.memory
      }
    }
  }]

  template_scaling = {
    min_instance_count = var.min_instances
    max_instance_count = var.max_instances
  }

  # use_vertex_ai relies on the Cloud Run runtime service account's ADC
  # identity, so it needs Vertex AI access granted directly.
  service_account_project_roles = local.llm_service_account_roles

  members = ["allUsers"]

  depends_on = [google_project_service.apis]
}
