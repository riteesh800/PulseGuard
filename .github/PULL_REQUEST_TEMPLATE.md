## Summary

Describe what changed and why.

## Branching & Promotion Target

- [ ] Feature branch (`feature/*`) targeting `dev`, **OR** release PR from `dev` targeting `main`
- [ ] Linked issue or milestone noted

## Verification Checklist

- [ ] Backend checks pass (`pytest`, `ruff check`, `mypy`, `bandit`)
- [ ] ML model validation gate passes (`python -m app.ml.validation` & `pytest tests/test_ml_model_validation.py`)
- [ ] Frontend checks pass (`npm run lint`, `npm test`, `npm run build`)
- [ ] No secrets, `.env` files, or credentials included
- [ ] Security impact reviewed (auth isolation, SSRF, secret handling)
- [ ] Documentation updated (`docs/` or `README.md`) if behavior or config changed
