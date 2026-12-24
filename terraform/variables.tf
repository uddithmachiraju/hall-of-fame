
# Default variables for the Terraform configuration
variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "name_prefix" {
  description = "Prefix for all resource names"
  type        = string
  default     = "hof"
}

# EC2 key pair name
variable "key_name" {
  description = "Name of an existing EC2 key pair (used for SSH)"
  type        = string
}

# Variables for CIDR blocks for client access
variable "client_cidr_blocks" {
  description = "List of CIDR blocks for client access (Only these IPs can reach the load balancer and SSH.)"
  type        = list(string)
}

# Redis variables
variable "redis_node_type" {
  description = "Instance type for the Redis cluster"
  type        = string
  default     = "cache.m7g.large"
}

# MongoDB variables
variable "mongo_instance_type" {
  description = "Instance type for the MongoDB instance"
  type        = string
  default     = "m6i.large"
}

# Application variables
variable "app_instance_type" {
  description = "Instance type for the application instances"
  type        = string
  default     = "c6i.xlarge"
}

variable "asg_min_size" {
  description = "Minimum size for the Auto Scaling Group"
  type        = number
  default     = 2
}

variable "asg_max_size" {
  description = "Maximum size for the Auto Scaling Group"
  type        = number
  default     = 3
}

# ECR Variables
variable "image_tag" {
  description = "Tag of the image you push to ECR"
  type        = string
  default     = "latest"
}

# Worker variables
variable "worker_instance_type" {
  description = "Instance type for the worker instances"
  type        = string
  default     = "c6i.large"
}


# SMTP variables
variable "smtp_username" {
  description = "SMTP username for sending emails"
  type        = string
}

variable "smtp_password" {
  description = "SMTP password for sending emails"
  type        = string
}

variable "smtp_from_email" {
  description = "SMTP from email for sending emails"
  type        = string
}
