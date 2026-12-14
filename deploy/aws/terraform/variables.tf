variable "region" {
  description = "AWS region. af-south-1 (Cape Town) must be enabled in the account first."
  type        = string
  default     = "af-south-1"
}

variable "project" {
  description = "Name used for resources, tags and the SSM parameter path."
  type        = string
  default     = "dhis2-health"
}

variable "instance_type" {
  description = "EC2 instance type. 4 GB of memory is the practical minimum for Superset, PostgreSQL and the ETL."
  type        = string
  default     = "t3.medium"
}

variable "root_volume_gb" {
  description = "Size of the encrypted gp3 root volume."
  type        = number
  default     = 30
}

variable "app_tarball" {
  description = "Path to the application archive built by deploy.sh (git archive of HEAD)."
  type        = string
  default     = "../build/app.tar.gz"
}

variable "dhis2_base_url" {
  description = "DHIS2 server to extract from."
  type        = string
  default     = "https://play.im.dhis2.org/stable-2-43-3"
}

variable "dhis2_username" {
  description = "DHIS2 user."
  type        = string
  default     = "admin"
}

variable "dhis2_password" {
  description = "DHIS2 password."
  type        = string
  default     = "district"
  sensitive   = true
}

variable "alert_email" {
  description = "Email for the monthly budget alert. Empty disables the budget."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  description = "Monthly cost at which the budget alert fires."
  type        = number
  default     = 60
}
