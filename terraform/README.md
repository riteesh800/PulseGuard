# PulseGuard Terraform Infrastructure (Optional Cloud Extension)

> **Cost & Safety Warning:** Applying Terraform creates real AWS resources (EC2 instance, EBS storage, public IPv4 address, VPC data transfer) that incur charges. Local Docker Compose and local Kubernetes (`kind` / `minikube`) are the default student demonstration environments. **Do not run `terraform apply` without explicit authorization and an AWS budget alert configured.**

## Architecture

- `modules/network`: Isolated non-production VPC (`10.40.0.0/16`), public subnet, Internet Gateway, and Security Group allowing HTTP (`80`), HTTPS (`443`), and SSH (`22`) restricted strictly to `var.allowed_ssh_cidrs`.
- `modules/compute`: Single cost-conscious Ubuntu 24.04 EC2 host (`t3.small` default) with encrypted `gp3` EBS volume, **IMDSv2 enforced** (`http_tokens = "required"`), and Docker Engine bootstrap.
- `environments/dev`: Composes the network and compute modules with ownership/cost tags.

## Validation & Review Workflow

```bash
cd terraform/environments/dev
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your personal /32 IP CIDR and existing EC2 key pair name

terraform fmt -check -recursive ../..
terraform init -backend=false
terraform validate
terraform plan -out=tfplan
```

Review `tfplan` carefully before any intentional apply:

```bash
terraform apply tfplan
```

## Teardown (Prevent Ongoing Charges)

```bash
terraform destroy
```

Verify in the AWS Console that the EC2 instance, EBS volumes, and Elastic/public IPv4 resources are fully terminated.
