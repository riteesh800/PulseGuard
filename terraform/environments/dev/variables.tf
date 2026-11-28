variable "aws_region" {
  type        = string
  default     = "us-east-1"
  description = "AWS region for non-production PulseGuard deployment"
}

variable "environment" {
  type        = string
  default     = "dev"
  description = "Deployment environment name"

  validation {
    condition     = contains(["dev", "staging"], var.environment)
    error_message = "Default Terraform blueprint is restricted to non-production environments (dev or staging)."
  }
}

variable "owner" {
  type        = string
  default     = "student-devops-team"
  description = "Owner tag for cost tracking"
}

variable "instance_type" {
  type        = string
  default     = "t3.small"
  description = "Cost-bounded EC2 instance size"
}

variable "allowed_ssh_cidrs" {
  type        = list(string)
  description = "Explicit operator CIDR(s) allowed for SSH (e.g. ['203.0.113.10/32'])"
}

variable "ssh_key_name" {
  type        = string
  description = "Existing AWS EC2 KeyPair name"
}
