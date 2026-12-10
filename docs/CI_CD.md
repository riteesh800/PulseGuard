# CI/CD Workflow, Git Branching Strategy & Live Deployment

## Structured Git Branching Strategy (`main`, `dev`, `feature/*`)

PulseGuard follows a strict three-tier Git promotion model:

| Branch | Purpose | Source | Deployment / Triggers |
|---|---|---|---|
| `main` | Protected production release branch | PRs from `dev` (or `hotfix/*`) only | Triggers **CI**, **DevSecOps**, **GHCR Release**, and **Automatic Render Live Deployment** |
| `dev` | Integration & staging verification branch | PRs from `feature/*` branches | Triggers **CI** (code + ML model validation + Docker builds) and **DevSecOps** |
| `feature/*` | Short-lived feature / fix development branches | Branched from `dev` | Triggers **CI** & **DevSecOps** on push and on every Pull Request |

### Enforcement in CI & GitHub Repository Settings

1. **Automated CI Gate (`branch-policy-check` in `.github/workflows/ci.yaml`):**
   - Rejects Pull Requests targeting `main` unless they originate from `dev`, `hotfix/*`, or `release/*`.
   - Rejects Pull Requests targeting `dev` unless they originate from `feature/*` (or `feat/*`, `fix/*`, `docs/*`, `chore/*`, `hotfix/*`).
2. **Recommended GitHub Branch Protection Rules (`Settings -> Branches -> Add rule`):**
   - Protect **`main`** and **`dev`**:
     - Require a pull request before merging (`1` approval on `main` via `.github/CODEOWNERS`).
     - Require status checks to pass before merging:
       - `Enforce Branching Strategy (main / dev / feature/*)`
       - `Backend Lint, Typecheck & Postgres/Redis Tests`
       - `ML Model Validation Tests`
       - `Frontend Lint, Tests & Production Build`
       - `Validate Container Builds & Compose Config`
       - `Secret Detection (Gitleaks)`
       - `Python SAST (Bandit) & pip-audit`
       - `Frontend Dependency Audit (npm audit)`
     - Disallow force pushes and branch deletions on `main` and `dev`.

---

## Automated GitHub Actions Workflows

1. **CI Pipeline (`.github/workflows/ci.yaml`):**
   - Runs on **every Pull Request** and pushes to `main`, `dev`, and `feature/**`.
   - **`backend-quality-and-tests`**: Spins up real `postgres:16.6-alpine3.20` and `redis:7.4.1-alpine3.20` service containers, runs `ruff check`, `mypy`, `alembic upgrade head`, full `pytest` suite + coverage XML, and `demo-target` tests.
   - **`ml-model-validation`**: Runs the automated ML Model Validation Gate (`python -m app.ml.validation` verifying schema, held-out accuracy/precision/recall/F1/ROC-AUC thresholds, behavioral monotonicity slices, determinism, edge-case robustness, and inference latency SLA) plus `pytest tests/test_ml_model_validation.py`, uploading JSON/JUnit reports.
   - **`frontend-quality-and-tests`**: Runs ESLint, Vitest unit/component tests, and `tsc -b && vite build`.
   - **`docker-build-validation`**: Validates `compose.yaml` + `compose.observability.yaml` and builds all 5 Dockerfiles (`api`, `worker`, `frontend`, `demo-target`, `render`) without pushing on PRs.
   - Least privilege: `permissions: contents: read`.

2. **DevSecOps Security Pipeline (`.github/workflows/security.yaml`):**
   - Runs on **every Pull Request**, pushes to `main`/`dev`/`feature/**`, and weekly Monday schedule.
   - Runs Gitleaks secret scanning (`.gitleaks.toml`), Bandit SAST, `pip-audit --strict`, `npm audit --omit=dev --audit-level=high`, and Trivy filesystem + container vulnerability scans.

3. **Production Deployment Pipeline (`.github/workflows/deploy.yaml`):**
   - Runs automatically when approved changes are **merged/pushed to `main`** (or via `workflow_dispatch`).
   - Re-verifies code & ML validation gates, triggers automatic live deployment to **Render** via `secrets.RENDER_DEPLOY_HOOK_URL`, and polls `${{ vars.LIVE_APP_URL }}/health/ready` for HTTP `200`. See [docs/RENDER_DEPLOY.md](RENDER_DEPLOY.md).

4. **Container Release Pipeline (`.github/workflows/release.yaml`):**
   - Runs on pushes to `main` and SemVer tags (`v*.*.*`), publishing immutable SHA-tagged images to GHCR (`ghcr.io`), running Trivy digest scans, and generating CycloneDX SBOM artifacts.

5. **Action Version Pinning:**
   - All third-party GitHub Actions are pinned to immutable 40-character commit SHAs with version tag comments.
