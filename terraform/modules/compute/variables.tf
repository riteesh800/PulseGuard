variable "name_prefix" {
  type = string
}

variable "instance_type" {
  type    = string
  default = "t3.small"
}

variable "subnet_id" {
  type = string
}

variable "security_group_id" {
  type = string
}

variable "ssh_key_name" {
  type        = string
  description = "Pre-existing AWS EC2 KeyPair name (never commit private keys)"
}

variable "common_tags" {
  type = map(string)
}
