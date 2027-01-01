# BRAIN Research Intelligence System — Autonomous Engine

Local-first WorldQuant BRAIN quantitative research and autonomous simulation
workflow.

## Setup
1. Use Python 3.11+.
2. Create a virtual environment: `python -m venv .venv`
3. Activate it: `.venv\Scripts\Activate.ps1` (PowerShell) or `source .venv/bin/activate` (WSL/Linux).
4. Install: `pip install -r requirements.txt`
5. Copy `.env.example` to `.env`; keep real credentials local.
6. Run `PYTHONPATH=src .venv/bin/python scripts/init_db.py`, then `scripts/check_setup.py`.
7. Run tests with `PYTHONPATH=src .venv/bin/python -m pytest tests/ -q`.

## Autonomous simulation authorization & safety

Unattended BRAIN simulation research is explicitly enabled in
`config/research.yaml` (`simulation_policy.enabled: true`, `dry_run: false`,
`allow_automatic_submission: true`, `require_human_approval: false`,
`autonomous.enabled: true`).

Hard prohibitions remain enforced in code and config:
- `allow_alpha_submission: false` (no automated alpha submission)
- `allow_live_trading: false` (no live trading or financial transactions)
- No CAPTCHA/biometric/Persona bypass (`scripts/authenticate.py` is interactive)
- No blind retries of `POST /simulations`; ambiguous jobs record
  `SUBMISSION_UNKNOWN` and block further submissions until reconciled
- Global max concurrency: **4** active simulations across all regions/universes
- Strict distinct-field rule: **exactly 2 or 3 distinct data fields**
- Qualification target: **10** distinct qualifying alphas, each with completed
  correlation checks and a test-period Sharpe above 1.0, and with actual completed
  results meeting **`Sharpe > 2.2` AND `Fitness > 1.0`** simultaneously
  and no failed BRAIN platform checks (pending checks are reported, not blocking)

## Core commands

Run with `PYTHONPATH=src .venv/bin/python`.

| Command | Purpose |
|---|---|
| `scripts/discover_regions.py [--live]` | Inspect cached or live `OPTIONS /simulations` region/universe/delay evidence |
| `scripts/sync_regions.py [--live]` | Refresh regional snapshots or run bounded read-only sync for evidenced configs |
| `scripts/sync_all.py [--live]` | Full bounded read-only metadata, OPTIONS, dataset, and field synchronization |
| `scripts/alpha_research.py --field-counts 2 3` | Prepare validated 2- or 3-field candidates in SQLite (never submits) |
| `scripts/simulation_queue.py inspect` | Inspect policy, queued/active jobs, and results |
| `scripts/run_autonomous_research.py` | Start the persistent autonomous research & simulation loop (supports `run`/`resume`/`stop`/`status` and `--stop`/`--resume`/`--status` shortcuts) |
| `scripts/research_status.py` | Live `qualifying_alphas_found / 10` counter, queue, and health status |
| `scripts/monitor_simulations.py --once` | Poll active simulations conservatively (no resubmission) |
| `scripts/simulation_report.py --output reports/simulation_report.md` | Queue, qualification progress, results, and evidence-linked feedback |
| `scripts/autonomous_report.py --output reports/autonomous_report.md` | Markdown autonomous research progress report |
| `scripts/generate_reports.py` | Regenerate inventory, compatibility, regional, sync, and field-rule reports |

See `howtouse.md`, `docs/ARCHITECTURE.md`, `docs/SIMULATION_ENGINE.md`,
`docs/SIMULATION_SAFETY.md`, `docs/INGESTION_STATUS.md`, `docs/CHANGELOG.md`,
and `docs/TODO.md`.
