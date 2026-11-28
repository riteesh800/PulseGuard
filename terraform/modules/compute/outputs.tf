output "instance_id" {
  value       = aws_instance.pulseguard_host.id
  description = "EC2 instance identifier"
}

output "public_ip" {
  value       = aws_instance.pulseguard_host.public_ip
  description = "Public IPv4 address of the non-production PulseGuard host"
}
