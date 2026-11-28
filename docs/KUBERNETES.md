# Kubernetes Deployment Guide (Helm + kind / Minikube)

> **Environment Status:** Helm templates and manifests are implemented and structured for local `kind` / `minikube` clusters. Live cluster deployment is marked **not yet executed in this workspace** because `kubectl`, `helm`, `kind`/`minikube`, and `docker` are not installed on this machine.

## Architecture in Kubernetes

The Helm chart at `deploy/helm/pulseguard` deploys independent, independently scalable components:

- `Deployment/api` + `Service/api` + `PodDisruptionBudget` (`/health/live`, `/health/ready`, `startupProbe`)
- `Deployment/scheduler` + `Service/scheduler` (stateless DB-driven scheduler)
- `Deployment/worker` + `Service/worker` + `HorizontalPodAutoscaler` (`autoscaling/v2`, min 1, max 5) + `PodDisruptionBudget`
- `Deployment/frontend` + `Service/frontend` (unprivileged Nginx serving static React bundle + `/api` proxy)
- `Deployment/demo-target` (enabled via `values-local.yaml`)
- `Deployment/postgres` + `PVC/postgres-data` and `Deployment/redis` + `PVC/redis-data` (for local demo)
- `Job/pulseguard-db-migrate-*` (`post-install,post-upgrade` Helm hook running `alembic upgrade head`)
- `ServiceAccount/pulseguard-app` + least-privilege `Role/RoleBinding`
- `NetworkPolicy/worker-ssrf-egress-guard` (blocks worker egress to RFC1918 and cloud metadata `169.254.0.0/16`)

## Local Deployment Steps (`kind` example)

### 1. Create cluster and load local images
```bash
kind create cluster --name pulseguard
docker build -f docker/api.Dockerfile -t pulseguard/pulseguard-api:local .
docker build -f docker/worker.Dockerfile -t pulseguard/pulseguard-worker:local .
docker build -f docker/frontend.Dockerfile -t pulseguard/pulseguard-frontend:local .
docker build -f demo-target/Dockerfile -t pulseguard/pulseguard-demo-target:local ./demo-target

kind load docker-image pulseguard/pulseguard-api:local --name pulseguard
kind load docker-image pulseguard/pulseguard-worker:local --name pulseguard
kind load docker-image pulseguard/pulseguard-frontend:local --name pulseguard
kind load docker-image pulseguard/pulseguard-demo-target:local --name pulseguard
```

### 2. Create Kubernetes Secret (never commit real secret values)
```bash
kubectl create namespace pulseguard
kubectl create secret generic pulseguard-secrets -n pulseguard \
  --from-literal=POSTGRES_PASSWORD="change_me_local_k8s_pw" \
  --from-literal=DATABASE_URL="postgresql+asyncpg://pulseguard:change_me_local_k8s_pw@postgres:5432/pulseguard" \
  --from-literal=SYNC_DATABASE_URL="postgresql+psycopg2://pulseguard:change_me_local_k8s_pw@postgres:5432/pulseguard" \
  --from-literal=JWT_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  --from-literal=FIELD_ENCRYPTION_KEY="$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')" \
  --from-literal=METRICS_AUTH_TOKEN="local-k8s-metrics-token" \
  --from-literal=DEMO_REMEDIATION_SECRET="local-k8s-demo-hmac-secret"
```

### 3. Validate & Deploy Helm Chart
```bash
helm lint deploy/helm/pulseguard -f deploy/helm/pulseguard/values.yaml -f deploy/helm/pulseguard/values-local.yaml
helm upgrade --install pulseguard deploy/helm/pulseguard \
  -n pulseguard \
  -f deploy/helm/pulseguard/values.yaml \
  -f deploy/helm/pulseguard/values-local.yaml
```

### 4. Demonstrate Self-Healing, Scaling, Rollout & Rollback
- **Pod Restart / Self-Healing:**
  ```bash
  kubectl delete pod -n pulseguard -l app.kubernetes.io/component=worker --wait=false
  kubectl get pods -n pulseguard -w
  ```
- **Worker Scaling (requires `metrics-server` in cluster):**
  ```bash
  kubectl get hpa -n pulseguard
  kubectl scale deployment/worker -n pulseguard --replicas=3
  ```
- **Rolling Update & Rollback:**
  ```bash
  helm upgrade pulseguard deploy/helm/pulseguard -n pulseguard -f deploy/helm/pulseguard/values.yaml -f deploy/helm/pulseguard/values-local.yaml --set api.replicas=2
  kubectl rollout status deployment/api -n pulseguard
  helm rollback pulseguard 1 -n pulseguard
  ```
- **Teardown:**
  ```bash
  helm uninstall pulseguard -n pulseguard
  kind delete cluster --name pulseguard
  ```

## Known Single Points of Failure (Local Profile)
The minimal local profile uses single-replica PostgreSQL, Redis, and Scheduler pods. Production HA requires managed multi-AZ PostgreSQL (e.g., RDS), Redis Sentinel/Cluster, `api.replicas >= 2` with `PodDisruptionBudget`, and leader-elected scheduler replicas.
