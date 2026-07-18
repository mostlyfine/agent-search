variable "project_id" {
  type        = string
  description = "GCP project ID to deploy the Cloud Run service into."
}

variable "region" {
  type        = string
  description = "GCP region for the Cloud Run service (e.g. asia-northeast1)."
}

variable "service_name" {
  type        = string
  description = "Cloud Run service name."
  default     = "agent-search"
}

variable "enable_apis" {
  type        = bool
  description = "Whether this config enables the required GCP APIs itself."
  default     = true
}

variable "create_artifact_registry" {
  type        = bool
  description = "Whether this config creates the Artifact Registry repository to hold the container image."
  default     = true
}

variable "artifact_registry_repository_id" {
  type        = string
  description = "Artifact Registry repository ID (used only when create_artifact_registry = true). Defaults to service_name."
  default     = null
}

variable "image" {
  type        = string
  description = "Full image reference for the docker/Dockerfile.all-in-one build (e.g. REGION-docker.pkg.dev/PROJECT_ID/REPO/agent-search:TAG). Building and pushing the image is out of scope for this config."
}

variable "use_vertex_ai" {
  type        = bool
  description = "Use Vertex AI (ADC via the Cloud Run runtime service account) instead of a Gemini API key."
  default     = true
}

variable "google_api_key_secret_id" {
  type        = string
  description = "Secret Manager secret ID holding the Gemini API key. Required only when use_vertex_ai = false."
  default     = null
}

variable "llm_model" {
  type        = string
  description = "Model name passed through to config.toml's [llm].model."
  default     = "gemini-flash-latest"
}

variable "github_token_secret_id" {
  type        = string
  description = "Secret Manager secret ID holding the GitHub token (must already exist)."
}

variable "slack_user_token_secret_id" {
  type        = string
  description = "Secret Manager secret ID holding the Slack user token (must already exist)."
}

variable "slack_bot_token_secret_id" {
  type        = string
  description = "Secret Manager secret ID holding the Slack bot token (must already exist)."
}

variable "port" {
  type        = number
  description = "Container port Cloud Run routes external traffic to (the Slack Bot interface; it reads $PORT dynamically)."
  default     = 8080
}

variable "cpu" {
  type        = string
  description = "CPU limit for the container."
  default     = "1"
}

variable "memory" {
  type        = string
  description = "Memory limit for the container (all three processes run in one container, so keep headroom above a single-process default)."
  default     = "1Gi"
}

variable "min_instances" {
  type        = number
  description = "Minimum number of warm instances (0 allows scale-to-zero)."
  default     = 0
}

variable "max_instances" {
  type        = number
  description = "Maximum number of instances."
  default     = 2
}

variable "session_storage_bucket_name" {
  type        = string
  description = "GCS bucket name for session (conversation history) storage. Must be globally unique across all of GCP. When set, this bucket is created and the Cloud Run service is wired to use session backend=\"gcs\" automatically. Leave null to keep the default in_memory session backend."
  default     = null
}

variable "session_gcs_prefix" {
  type        = string
  description = "Object path prefix inside the session storage bucket (used only when session_storage_bucket_name is set)."
  default     = "agent-search-sessions"
}
