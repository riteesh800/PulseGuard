# CI/CD Workflow and Repository Hygiene

## Branching Strategy

- `main`: Protected integration branch; all features and fixes arrive through short-lived feature branches (`feat/...`, `fix/...`, `docs/...`) and pull requests.
- Required GitHub settings to configure manually in repository **Settings -> Branches -> Branch protection rules**:
  1. Require a pull request before merging to `main`.
  2. Require status checks to pass before merging:
     - `Backend Lint, Typecheck & Postgres/Redis Tests`
     - `Frontend Lint, Tests & Production Build`
     - `Validate Container Builds & Compose Config`
     - `Secret Detection (Gitleaks)`
     - `Python SAST (Bandit) & pip-audit`
     - `Frontend Dependency Audit (npm audit)`
  3. Disallow force pushes and branch deletions on `main`.

## Automated GitHub Actions Workflows

1. **CI Pipeline (`.github/workflows/ci.yaml`):**
   - Runs on pull requests and pushes to `main`.
   - Spins up real `postgres:16.6-alpine3.20` and `redis:7.4.1-alpine3.20` service containers.
   - Runs `ruff check`, `mypy`, `alembic upgrade head`, full `pytest` + coverage XML, `demo-target` tests, ESLint, Vitest, Vite production build, Compose config validation, and Docker builds (`push: false`).
   - Least privilege: `permissions: contents: read`. Safe for forked PRs (no registry or deployment secrets exposed).

2. **Release Pipeline (`.github/workflows/release.yaml`):**
   - Runs only on pushes to `main`, release tags (`v*.*.*`), or manual `workflow_dispatch` (explicitly skips `pull_request`).
   - Logs in to GHCR (`ghcr.io`) using scoped `GITHUB_TOKEN` (`packages: write`).
   - Tags images immutably by commit SHA (`sha-<shortsha>`) and optional SemVer tag — never relying solely on `latest`.
   - Runs Trivy image scan on the pushed digest and uploads a CycloneDX JSON SBOM artifact via `anchore/sbom-action`.

3. **Action Version Pinning:**
   - All third-party GitHub Actions are pinned to immutable 40-character commit SHAs verified via `git ls-remote`, with version tag comments for maintainability. Review and bump SHAs quarterly or via Dependabot.
