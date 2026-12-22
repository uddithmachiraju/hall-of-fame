variable "name" {
  description = "backend or worker"
  type        = string
}

variable "name_prefix" {
  type = string
}

variable "ami_id" {
  type = string
}

variable "instance_type" {
  type = string
}

variable "key_name" {
  type = string
}

variable "subnet_ids" {
  type = list(string)
}

variable "security_group_id" {
  type = string
}

variable "instance_profile_name" {
  type = string
}

variable "region" {
  type = string
}

variable "image" {
  description = "Full ECR image, e.g. 123.dkr.ecr.us-east-1.amazonaws.com/app:latest"
  type        = string
}

variable "command" {
  description = "Container command. Empty = the image's default command."
  type        = string
  default     = ""
}

variable "env" {
  description = "Environment variables for the container"
  type        = map(string)
}

variable "min_size" {
  type = number
}

variable "max_size" {
  type = number
}

variable "target_group_arns" {
  description = "Load balancer target groups to register with (backend only)"
  type        = list(string)
  default     = []
}

variable "scale_on_cpu" {
  description = "Add or remove instances to keep average CPU near 60%"
  type        = bool
  default     = false
}
