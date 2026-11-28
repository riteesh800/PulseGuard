# Terraform Cloud Deployment Guide (Optional)

> **Important Status:** Terraform configuration under `terraform/` has been written with cost and security safeguards, and is **not yet tested against a live AWS account** (`terraform` CLI and cloud credentials are absent in the local environment, and `terraform apply` is approval-gated by policy).

## Design Summary

- **Provider:** AWS (`hashicorp/aws ~> 5.75`)
- **Modules:**
  - `terraform/modules/network`: VPC (`10.40.0.0/16`), public subnet, IGW, route table, Security Group (`80`/`443`, plus `22` restricted strictly to `var.allowed_ssh_cidrs` — validation blocks `0.0.0.0/0`!).
  - `terraform/modules/compute`: Cost-bounded `t3.small` Ubuntu 24.04 EC2 instance with encrypted 20 GiB `gp3` EBS volume, **IMDSv2 enforced** (`http_tokens = "required"`), and Docker + Compose installation via `user_data`.
- **Environment:** `terraform/environments/dev` (`environment` restricted to `dev` or `staging`).

## Validation & Plan Review

```bash
cd terraform/environments/dev
cp terraform.tfvars.example terraform.tfvars
# Set allowed_ssh_cidrs = ["<YOUR_PUBLIC_IP>/32"] and ssh_key_name

terraform fmt -check -recursive ../..
terraform init -backend=false
terraform validate
terraform plan -out=tfplan
```

## Cost & Teardown Safeguards

- Running `t3.small` + 20 GiB `gp3` EBS + public IPv4 incurs continuous AWS hourly/monthly charges.
- **Never run `terraform apply` without explicit stakeholder approval.**
- Tear down immediately after demonstration:
  ```bash
  terraform destroy
  ```
- Confirm EBS volumes and snapshots are removed in AWS EC2 Console so no residual storage charges continue.
