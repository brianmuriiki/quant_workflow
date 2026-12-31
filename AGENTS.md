# Research rules

- Start from a falsifiable economic hypothesis and explain why each field may predict returns.
- Preserve the original hypothesis when refining expressions.
- Prefer structurally different ideas over cosmetic variants.
- Never invent fields, operators, API responses, or metrics.
- Verify field type, region, universe coverage, delay, and availability.
- Keep CHN and ASI profiles separate.
- Local files and SQLite are canonical for experiments; Notion stores curated knowledge and reports.
- Never put credentials or tokens in prompts, logs, Git, or Notion.
- All API calls must go through the dedicated adapter.
- Phase 1 is dry-run only.
- Proposed starting caps: 5 simulations/run, 20/day, 2 concurrent. These are configurable suggestions, not platform quotas.
- Stop on auth, quota, rate-limit, or unexpected errors; never blindly retry simulation POSTs.
- Never automate alpha submission or production deployment; never bypass CAPTCHA or biometric checks.
- Require out-of-sample and robustness checks; do not select solely on in-sample Sharpe.
