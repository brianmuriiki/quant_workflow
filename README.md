# BRAIN Research Intelligence System — Phase 2

Starter workspace for a local-first WorldQuant BRAIN research workflow orchestrated by OpenCode.

## Setup
1. Use Python 3.11+ and install OpenCode.
2. Create a virtual environment: `python -m venv .venv`
3. Activate it: `.venv\Scripts\Activate.ps1` (PowerShell) or `source .venv/bin/activate` (WSL/Linux).
4. Install: `pip install -r requirements.txt`
5. Copy `.env.example` to `.env`; keep real credentials local.
6. Run `python scripts/init_db.py`, then `python scripts/check_setup.py`.
7. Run tests with `pytest`.

## Phase 2 safety
Simulation mode is implemented but remains disabled/dry-run by default
(`simulation_policy.enabled: false`, `dry_run: true`,
`allow_automatic_submission: false`). No live BRAIN simulation, alpha submission,
or live trading has been executed. The simulation adapter only makes network
calls when policy gates, a valid saved session, and explicit `--confirm-live`
are all present. Alpha submission and live trading are hard-prohibited.

## Research tools (local, no simulation submission)

Run with `PYTHONPATH=src .venv/bin/python`.

| Command | Purpose |
|---|---|
| `scripts/ingest_fields.py` | Interruption-safe field ingestion (≤5 new pages/run, cache reuse, atomic persistence) |
| `scripts/dataset_priority.py --top 12` | Transparent dataset research priority scoring (metadata only) |
| `scripts/research_catalogue.py build` / `validate` / `inspect` / `search` / `navigate` / `evidence` | Unified dataset-field catalogue operations |
| `scripts/field_scout.py --limit 0` | Field Scout metadata/research-relevance scoring (not alpha prediction) |
| `scripts/generate_hypotheses.py` | Generate A–J research hypotheses from verified fields/operators |
| `scripts/validate_expression.py --expression "..."` | Validate a Fast Expression against local catalogues (never modifies input) |
| `scripts/alpha_research.py` / `--list` | Prepare validated research candidates in the local ledger (never submits) |
| `scripts/generate_reports.py` | Regenerate Markdown reports in `reports/` |
| `scripts/simulation_queue.py` (`inspect`, `add --experiment-id 8`, `pause`, `resume`) | Inspect/prepare local simulation queue (no network) |
| `scripts/run_simulations.py --dry-run [--max-submissions 1]` | Preview proposed simulation payloads (no network); live requires policy gates + `--confirm-live` |
| `scripts/monitor_simulations.py --once` | Conservative live polling after approval (requires enabled live policy) |
| `scripts/simulation_report.py` | Local queue/results/evidence-linked feedback report (no network) |

See `docs/ARCHITECTURE.md`, `docs/RESEARCH_DATA_DICTIONARY.md`,
`docs/INGESTION_STATUS.md`, `docs/PROJECT_ROADMAP.md`, `docs/TODO.md`,
`docs/SIMULATION_ENGINE.md`, and `docs/SIMULATION_SAFETY.md`.
