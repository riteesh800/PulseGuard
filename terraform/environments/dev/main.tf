locals {
  name_prefix = "pulseguard-${var.environment}"
  common_tags = {
    Project     = "PulseGuard"
    Environment = var.environment
    Owner       = var.owner
    ManagedBy   = "Terraform"
    CostCenter  = "final-year-project"
  }
}

module "network" {
  source = "../../modules/network"

  name_prefix       = local.name_prefix
  allowed_ssh_cidrs = var.allowed_ssh_cidrs
  common_tags       = local.common_tags
}

module "compute" {
  source = "../../modules/compute"

  name_prefix       = local.name_prefix
  instance_type     = var.instance_type
  subnet_id         = module.network.public_subnet_id
  security_group_id = module.network.security_group_id
  ssh_key_name      = var.ssh_key_name
  common_tags       = local.common_tags
}
