variable "name_prefix" {
  type        = string
  description = "Resource name prefix"
}

variable "vpc_cidr" {
  type        = string
  default     = "10.40.0.0/16"
  description = "CIDR block for PulseGuard non-production VPC"
}

variable "public_subnet_cidr" {
  type        = string
  default     = "10.40.1.0/24"
  description = "CIDR block for public subnet"
}

variable "allowed_ssh_cidrs" {
  type        = list(string)
  description = "Explicit operator CIDR blocks permitted for SSH access (never 0.0.0.0/0)"

  validation {
    condition     = length(var.allowed_ssh_cidrs) > 0 && !contains(var.allowed_ssh_cidrs, "0.0.0.0/0")
    error_message = "allowed_ssh_cidrs must contain at least one explicit CIDR and cannot open SSH to 0.0.0.0/0."
  }
}

variable "common_tags" {
  type        = map(string)
  description = "Ownership and cost tracking tags"
}
