
variable "name_prefix" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "client_cidr_blocks" {
  type = list(string)
}

variable "loadgen_public_ip" {
  type = string
}
