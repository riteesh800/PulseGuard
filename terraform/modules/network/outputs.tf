output "vpc_id" {
  value       = aws_vpc.this.id
  description = "VPC identifier"
}

output "public_subnet_id" {
  value       = aws_subnet.public.id
  description = "Public subnet identifier"
}

output "security_group_id" {
  value       = aws_security_group.host.id
  description = "Host security group identifier"
}
