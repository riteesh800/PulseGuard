# Live Deployment Guide (Render + GitHub Actions CD)

PulseGuard supports one-click Blueprint provisioning on **Render** (`render.yaml`) paired with automatic continuous deployment whenever approved changes are merged into `main` (`.github/workflows/deploy.yaml`).

---

## Architecture on Render

`render.yaml` provisions three interconnected services on Render's free tier:

1. **`pulseguard-web`** (`runtime: docker`, `docker/render.Dockerfile`):
   - Builds the React + TypeScript production SPA and FastAPI backend into a single non-root container.
   - Runs `alembic upgrade head` on startup (`docker/render-start.sh`).
   - Serves both the React dashboard (`/`, `/monitors`, `/incidents`, etc.) and the REST API (`/api/v1/*`, `/health/live`, `/health/ready`, `/metrics`) from the same HTTPS origin so `HttpOnly`, `SameSite=Lax`, `Secure=true` cookies work seamlessly.
   - Runs embedded stateless scheduler + Celery worker (`PULSEGUARD_EMBEDDED_WORKERS=true`) so monitoring probes, ML risk evaluation, notifications, and HMAC remediation work end-to-end without requiring a separate paid worker dyno.
   - Configured with `autoDeploy: false` so production rollouts happen **only** via the CI/CD pipeline after tests and ML model validation gates succeed.
2. **`pulseguard-postgres`**: Render Managed PostgreSQL (`plan: free`).
3. **`pulseguard-redis`**: Render Key Value / Valkey (`type: keyvalue`, `plan: free`, `ipAllowList: []`).

---

## One-Time Render & GitHub Actions Setup

### 1. Create the Blueprint on Render
1. Sign in to [Render](https://render.com) and select **New + -> Blueprint**.
2. Connect the GitHub repository **`riteesh800/PulseGuard`** (`main` branch).
3. Render reads `render.yaml` and prompts for **`FIELD_ENCRYPTION_KEY`** (marked `sync: false`). Generate a valid 32-byte URL-safe base64 Fernet key locally:
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Paste that key into the `FIELD_ENCRYPTION_KEY` field and click **Apply**.
4. Wait for the initial Blueprint deployment to finish and note your live URL, e.g.:
   `https://pulseguard-web.onrender.com`

### 2. Wire Automatic Deployments on Merge to `main`
1. In the Render Dashboard, open **`pulseguard-web` -> Settings -> Deploy Hook** and copy the Deploy Hook URL (`https://api.render.com/deploy/srv-...`).
2. In your GitHub repository (`riteesh800/PulseGuard`), go to **Settings -> Secrets and variables -> Actions**:
   - **Repository Secret:** `RENDER_DEPLOY_HOOK_URL` = `<copied Render Deploy Hook URL>`
   - **Repository Variable:** `LIVE_APP_URL` = `https://<your-render-service>.onrender.com`
3. Every merge into `main` will now trigger `.github/workflows/deploy.yaml`, run the pre-deploy Code & ML Model Validation gate, call the Render Deploy Hook, and poll `${LIVE_APP_URL}/health/ready` until HTTP `200` is confirmed.
