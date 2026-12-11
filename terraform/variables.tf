############################
# General
############################
variable "region" {
  description = "AWS region."
  type        = string
  default     = "ap-south-1"
}

variable "name_prefix" {
  description = "Prefix for resource names and the Project tag (lowercase letters, digits, hyphens; max 20 chars)."
  type        = string
  default     = "leaderboard-bench"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,19}$", var.name_prefix))
    error_message = "name_prefix must start with a letter, use only lowercase letters, digits and hyphens, and be at most 20 characters."
  }
}

variable "vpc_cidr" {
  description = "CIDR of the VPC (must be at least a /16 so two /24 subnets fit)."
  type        = string
  default     = "10.20.0.0/16"
}

variable "admin_cidr_blocks" {
  description = "CIDRs allowed to SSH to the instances. Leave empty to use only SSM Session Manager (no inbound SSH)."
  type        = list(string)
  default     = []
}

variable "key_name" {
  description = "Optional EC2 key pair name for SSH. Null = no key pair (use SSM)."
  type        = string
  default     = null
}

variable "extra_tags" {
  description = "Extra tags applied to every resource."
  type        = map(string)
  default     = {}
}

variable "client_cidr_blocks" {
  description = "Your own public IP(s) as /32 CIDRs, e.g. [\"203.0.113.10/32\"]. They may reach port 80 of the front door (nginx, or a public ALB in autoscaling mode). Empty = nothing is reachable from outside the VPC. 0.0.0.0/0 is rejected."
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for c in var.client_cidr_blocks : can(cidrnetmask(c)) && c != "0.0.0.0/0"])
    error_message = "Each entry must be an IPv4 CIDR such as 203.0.113.10/32. Opening 0.0.0.0/0 is not allowed."
  }
}

variable "vcpu_quota" {
  description = "Your AWS 'Running On-Demand Standard instances' vCPU limit. Terraform stops at plan time if the peak vCPU use would exceed it. 0 disables the check."
  type        = number
  default     = 16
}

variable "root_volume_gb" {
  description = "Root EBS volume size (GB) for every instance."
  type        = number
  default     = 30
}

############################
# Deployment mode
############################
variable "enable_autoscaling" {
  description = "false = fixed app instances behind an nginx instance. true = Auto Scaling group behind an internal ALB (no nginx instance)."
  type        = bool
  default     = false
}

variable "app_instance_count" {
  description = "Number of fixed app instances (used only when enable_autoscaling = false)."
  type        = number
  default     = 2

  validation {
    condition     = var.app_instance_count >= 1
    error_message = "app_instance_count must be at least 1."
  }
}

variable "asg_min_size" {
  description = "Auto Scaling group minimum size."
  type        = number
  default     = 1
}

variable "asg_max_size" {
  description = "Auto Scaling group maximum size (keep it within your vCPU quota)."
  type        = number
  default     = 3
}

variable "asg_desired_capacity" {
  description = "Auto Scaling group starting size."
  type        = number
  default     = 1
}

variable "asg_cpu_target" {
  description = "Target average CPU % the Auto Scaling group tries to hold."
  type        = number
  default     = 60
}

variable "health_check_path" {
  description = "HTTP path the ALB uses to check app health (must return 200 without auth)."
  type        = string
  default     = "/openapi.json"
}

############################
# Instance types (use fixed-performance families, not burstable t-types)
############################
variable "app_instance_type" {
  type    = string
  default = "c6i.xlarge"
}

variable "nginx_instance_type" {
  type    = string
  default = "c6i.large"
}

variable "redis_instance_type" {
  type    = string
  default = "c6i.large"
}

variable "mongo_instance_type" {
  type    = string
  default = "m6i.large"
}

variable "locust_instance_type" {
  type    = string
  default = "c6i.xlarge"
}

variable "locust_instance_count" {
  description = "Number of load-generator instances inside AWS. 0 = run your load script from your own machine (set client_cidr_blocks)."
  type        = number
  default     = 0

  validation {
    condition     = var.locust_instance_count >= 0
    error_message = "locust_instance_count cannot be negative."
  }
}

############################
# Application container
############################
variable "app_image" {
  description = "Full image URI to run. Empty = use <ECR repo created here>:<app_image_tag>."
  type        = string
  default     = ""
}

variable "app_image_tag" {
  description = "Tag of the image you push to the ECR repository created by this stack."
  type        = string
  default     = "latest"
}

variable "app_workers" {
  description = "Uvicorn workers per app instance. \"auto\" = number of vCPUs of the instance."
  type        = string
  default     = "auto"

  validation {
    condition     = can(regex("^(auto|[0-9]+)$", var.app_workers))
    error_message = "app_workers must be \"auto\" or a number."
  }
}

variable "ranking_backend" {
  type    = string
  default = "redis"

  validation {
    condition     = contains(["redis", "mongo"], var.ranking_backend)
    error_message = "ranking_backend must be redis or mongo."
  }
}

variable "ranking_board_set" {
  type    = string
  default = "global_all_time"

  validation {
    condition     = contains(["global_all_time", "all"], var.ranking_board_set)
    error_message = "ranking_board_set must be global_all_time or all."
  }
}

variable "bench_game_slug" {
  type    = string
  default = "bench-game"
}

variable "internal_api_enabled" {
  description = "Expose the unauthenticated /internal/info endpoint (safe here: only reachable from inside the VPC)."
  type        = bool
  default     = true
}

variable "redis_max_connections" {
  description = "REDIS_MAX_CONNECTIONS per app worker process."
  type        = number
  default     = 200
}

variable "mongo_max_pool_size" {
  description = "MONGO_MAX_POOL_SIZE per app worker process."
  type        = number
  default     = 200
}

variable "log_level" {
  type    = string
  default = "WARNING"
}

variable "mongo_db_name" {
  type    = string
  default = "throttlex"
}

variable "mongo_cache_gb" {
  description = "WiredTiger cache size (GB) for the Mongo container."
  type        = number
  default     = 2
}

variable "smtp_username" {
  description = "Required by the app settings, unused during load tests."
  type        = string
  default     = "unused"
}

variable "smtp_password" {
  type      = string
  default   = "unused"
  sensitive = true
}

variable "smtp_from_email" {
  type    = string
  default = "bench@example.com"
}

variable "extra_app_env" {
  description = "Any other environment variables your app settings require (KEY = VALUE). Merged last, so they override defaults."
  type        = map(string)
  default     = {}
}
