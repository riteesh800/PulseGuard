output "vpc_id" {
  value       = module.network.vpc_id
  description = "Provisioned VPC ID"
}

output "instance_id" {
  value       = module.compute.instance_id
  description = "Provisioned EC2 instance ID"
}

output "public_ip" {
  value       = module.compute.public_ip
  description = "Public IPv4 of PulseGuard host"
}

output "dashboard_url" {
  value       = "http://${module.compute.public_ip}"
  description = "Non-secret base URL for the deployed host (configure TLS before public use)"
}
