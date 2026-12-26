variable "region" {
  description = "AWS region allowed by the Learner Lab (RFC-003 in the application repository)."
  type        = string
  default     = "us-east-1"
}

variable "state_bucket" {
  description = "State bucket (TF_STATE_BUCKET), used to read the workshop-infra-k8s and workshop-infra-db outputs."
  type        = string
}

variable "package_dir" {
  description = "Folder with the code and its dependencies, built by the pipeline (pip install --target)."
  type        = string
  default     = "../build/package"
}

variable "jwt_secret_parameter" {
  description = "SSM SecureString with the issuer secret; written by the pipeline, outside the Terraform state (D2)."
  type        = string
  default     = "/workshop/hml/customer-auth/jwt-secret"
}

variable "log_retention_days" {
  description = "CloudWatch retention of the function logs; short on purpose, the environment is disposable."
  type        = number
  default     = 3
}

# No default: every pipeline job sets it (TF_VAR_jwt_secret_version), so it cannot be forgotten.
variable "jwt_secret_version" {
  description = "Version of the issuer secret in SSM; a new version changes the function configuration (see main.tf)."
  type        = string
}
