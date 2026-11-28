# GitOps with Argo CD

## Overview

PulseGuard separates **CI** (testing, scanning, building immutable SHA-tagged images in GitHub Actions) from **CD / GitOps** (Argo CD reconciling desired Kubernetes state declared in Git).

Manifests live in `deploy/argocd/`:
- `project.yaml`: Restricts deployment targets strictly to the `pulseguard` namespace (`AppProject`).
- `application-local.yaml`: Targets `deploy/helm/pulseguard` with `values.yaml` + `values-local.yaml` and enables `automated` sync (`prune: true`, `selfHeal: true`) for the local demo cluster.
- `application-prod-example.yaml`: Uses manual sync (`syncPolicy.automated` omitted) so production upgrades require explicit operator review.

## Local Argo CD Setup Commands

```bash
kubectl create namespace argocd
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/v2.13.2/manifests/install.yaml
kubectl wait --for=condition=available deployment/argocd-server -n argocd --timeout=180s

# Update repoURL in deploy/argocd/*.yaml to your GitHub fork/repo, then apply:
kubectl apply -f deploy/argocd/project.yaml
kubectl apply -f deploy/argocd/application-local.yaml

# Access Argo CD UI
kubectl port-forward svc/argocd-server -n argocd 8443:443
```

## Demonstrating Reconciliation & Drift Correction

1. **Automated Reconciliation:** Commit a change to `deploy/helm/pulseguard/values-local.yaml` (e.g. changing `worker.replicas: 1` -> `2` or bumping `imageTag`), push to `main`, and watch Argo CD sync the Deployment automatically.
2. **Self-Healing Drift Correction:** Run an out-of-band edit (`kubectl scale deployment/frontend -n pulseguard --replicas=3`). Because `selfHeal: true` is set on `pulseguard-local`, Argo CD detects `OutOfSync` drift and reverts replicas back to Git's declared state.
3. **Pruning Implications:** `prune: true` deletes Kubernetes resources that are removed from Git templates. In production (`application-prod-example.yaml`), keep manual sync enabled so accidental file removals do not immediately delete stateful resources.

## Secrets Management Outside Git

Secrets are **never** stored in Git or `values.yaml`. Local clusters create `pulseguard-secrets` imperatively via `kubectl create secret`. In production GitOps, integrate **External Secrets Operator (ESO)** pointing to AWS Secrets Manager / HashiCorp Vault, or **Bitnami Sealed Secrets** encrypted with cluster-scoped asymmetric keys.
