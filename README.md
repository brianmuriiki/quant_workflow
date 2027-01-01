# BRAIN Research Intelligence System — Phase 2 Multi-Region

Starter workspace for a local-first WorldQuant BRAIN research workflow orchestrated by OpenCode.

## Setup
1. Use Python 3.11+ and install OpenCode.
2. Create a virtual environment: `python -m venv .venv`
3. Activate it: `.venv\Scripts\Activate.ps1` (PowerShell) or `source .venv/bin/activate` (WSL/Linux).
4. Install: `pip install -r requirements.txt`
5. Copy `.env.example` to `.env`; keep real credentials local.
6. Run `python scripts/init_db.py`, then `python scripts/check_setup.py`.
7. Run tests with `pytest`.

## Phase 2 multi-region safety

Simulation mode remains **disabled and dry-run by default**:
`simulation_policy.enabled: false`, `dry_run: true`,
`allow_automatic_submission: false`, `allow_alpha_submission: false`,
`allow_live_trading: false`. The Phase 2 multi-region implementation and its
tests made **no live BRAIN API calls**. Existing ledger history is preserved:
the database retains 13 experiments and 6 recorded simulation results/jobs
(including the earlier 5 ASI MINVOL1M live simulations and experiment #8).
No alpha submission or live trading is implemented.

Local safety limits in `config/research.yaml`:
- Global concurrent simulations: **4** (`max_concurrent_simulations: 4`).
- Configurable per-batch / per-run / per-day caps: **5 / 5 / 20**.
- Expressions generated or queued under Phase 2 policy must use **exactly 2
  or 3 distinct data fields**; duplicate references count once and 1-field or
  4+-field expressions are rejected.
- Regional evidence uses explicit states: `verified`, `metadata_only`,
  `unchecked`, `unsupported`, `temporarily_unavailable`. Absence of cache
  evidence is never treated as proof a region is unsupported.

The first live simulation under the Phase 2 policy still requires explicit
human approval, a valid saved session, changed config gates, and
`--confirm-live`.

## Research tools (local, no simulation submission)

Run with `PYTHONPATH=src .venv/bin/python`.

| Command | Purpose |
|---|---|
| `scripts/ingest_fields.py` | Interruption-safe field ingestion (cached replay, atomic per-page persistence); accepts normalized region/universe/delay |
| `scripts/ingest_datasets.py` | Interruption-safe dataset ingestion (per-page persistence, cache reuse, bounded pages); accepts normalized region/universe/delay |
| `scripts/regional_intelligence.py` | Evidence-labelled regional intelligence report (`--write`); optional read-only `--discover` only with an authenticated session |
| `scripts/sync_platform.py --sync` | Local evidence-based platform synchronization (0 network calls) |
| `scripts/sync_platform.py --regional` / `--plan` / `--diff` | Inspect regional status, evidenced sync targets, and sync history |
| `scripts/sync_platform.py --full-sync` | Gated full read-only sync (metadata, OPTIONS regions, evidenced datasets/fields); requires authentication |
| `scripts/dataset_priority.py --top 12` | Transparent dataset research priority scoring (metadata only) |
| `scripts/research_catalogue.py build` / `validate` / `inspect` / `search` / `navigate` / `evidence` | Unified dataset-field catalogue operations |
| `scripts/field_scout.py --limit 0` | Field Scout metadata/research-relevance scoring (not alpha prediction) |
| `scripts/generate_hypotheses.py --max-fields 3` | Generate A–J multi-field hypotheses using 2/3 distinct fields from verified fields/operators |
| `scripts/validate_expression.py --expression "..." [--field-count-rule 2_or_3]` | Validate a Fast Expression against local catalogues (never modifies input) |
| `scripts/alpha_research.py` / `--list` | Prepare validated research candidates in the local ledger with strict 2/3-field validation (never submits) |
| `scripts/generate_reports.py` | Regenerate Markdown reports in `reports/` (includes regional, sync, field-rule reports) |
| `scripts/simulation_queue.py` (`inspect`, `add --experiment-id 8`, `pause`, `resume`) | Inspect/prepare local simulation queue (no network) |
| `scripts/run_simulations.py --dry-run [--max-submissions 1]` | Preview proposed simulation payloads (no network); live requires policy gates + `--confirm-live` |
| `scripts/monitor_simulations.py --once` | Conservative live polling after approval (requires enabled live policy) |
| `scripts/simulation_report.py` | Local queue/results/evidence-linked feedback report (no network) |

See `howtouse.md`, `docs/ARCHITECTURE.md`, `docs/RESEARCH_DATA_DICTIONARY.md`,
`docs/INGESTION_STATUS.md`, `docs/PROJECT_ROADMAP.md`, `docs/TODO.md`,
`docs/SIMULATION_ENGINE.md`, and `docs/SIMULATION_SAFETY.md`.


  Session   WorldQuant BRAIN research pipeline
  Continue  opencode -s ses_d32a805acffe1DoVaJfXANzR03