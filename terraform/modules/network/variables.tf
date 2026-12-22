variable "name_prefix" {
  type = string
}

variable "azs" {
  description = "Availability zones, one public subnet each"
  type        = list(string)
}
