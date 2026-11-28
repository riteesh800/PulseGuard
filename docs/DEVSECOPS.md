# DevSecOps Pipeline & Vulnerability Management

## Security Controls in CI (`.github/workflows/security.yaml`)

| Check | Tool | Failure Policy |
|---|---|---|
| Secret detection | Gitleaks (`gitleaks-action`) | Fails immediately on any detected secret across full Git history |
| Python SAST | Bandit (`bandit -r app -c pyproject.toml`) | Fails on medium/high severity findings (`0` current issues, `0` `#nosec` skips) |
| Python CVEs | `pip-audit --strict` | Fails on any known CVE in pinned Python packages |
| Node CVEs | `npm audit --omit=dev --audit-level=high` | Fails on high or critical runtime JS vulnerabilities |
| Filesystem & Image Scan | Trivy (`aquasecurity/trivy-action`) | Fails on `CRITICAL` container vulnerabilities (`ignore-unfixed: true`) |
| SBOM | `anchore/sbom-action` | Generates CycloneDX JSON SBOM artifact per released image |

## Vulnerability Remediation Workflow

1. **Detect:** Run `pip-audit` (backend) and `npm audit` (frontend) locally or inspect CI Security workflow logs.
2. **Triage:** Verify whether the vulnerability affects runtime code paths or only dev tooling; never silence findings with ignore flags just to force green CI.
3. **Remediate:** Upgrade affected packages cleanly, re-run full test suites (`pytest`, `vitest`, `vite build`), regenerate lock files (`backend/requirements.lock`, `frontend/package-lock.json`), and update `backend/pyproject.toml` / `docs/TECH_STACK.md`.
   - *Applied example during build:* Local `pip-audit` and `npm audit` identified CVEs in `fastapi 0.115.6`/`starlette 0.41.3`, `pyjwt 2.10.1`, `python-multipart 0.0.19`, `setuptools 65.5.0`, `pytest 8.3.4`, and `react-router-dom 6.28.0`. All were upgraded to patched releases (`fastapi 0.165.0`, `pyjwt 2.15.1`, `python-multipart 0.0.34`, `setuptools 84.2.1`, `pytest 9.2.0`, `react-router-dom 6.30.6`) and verified clean.

## Secret Exposure Incident & Rotation Procedure

Deleting a secret in a follow-up commit does **not** remove it from Git history. If a credential is ever committed:

1. **Revoke & rotate immediately:** Replace `JWT_SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, `DEMO_REMEDIATION_SECRET`, or webhook/SMTP credentials on the affected services first.
2. **Re-encrypt stored field secrets (if `FIELD_ENCRYPTION_KEY` rotated):** Use `cryptography.fernet.MultiFernet` with `[new_key, old_key]` during rotation to decrypt and re-encrypt `notification_channels.encrypted_config` and `remediation_configs` rows before retiring `old_key`.
3. **Purge Git history:** Use `git filter-repo --invert-paths` or BFG Repo-Cleaner on a mirror clone and force-push protected branches after team coordination, then request GitHub cache purge if public.
