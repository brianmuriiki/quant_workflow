# Changelog

## 2026-12-31 — Phase 1 completion through Phase 12 local framework

### Ingestion (Phase 2–3)
- Rewrote `src/brain_research/ingestion/fields.py` for interruption-safe
  per-page merging and persistence, cached-page replay, `max_pages` as new
  API page budget, explicit ingestion states (`in_progress`, `rate_limited`,
  `failed`, `partial`, `completed`), duplicate detection, count-change
  detection, run accounting (`api_offsets`, `cached_offsets`,
  `records_collected`, `records_new`, catalogue/dataset totals) and
  `ingestion_state` summary.
- Made `field_intelligence.save_catalogue` atomic (tmp + replace).
- Fixed `merge_catalogues` to preserve existing singular `source_record`
  alongside `source_records`.
- Added 19 regression tests in `tests/test_field_ingestion.py`.
- Completed analyst10: 425 → 1052 fields over 6 batches (26 new API pages,
  0 HTTP 429, 43 contiguous cached pages). Backups preserved.

### Unified catalogue (Phase 5)
- Extended `research_catalogue/catalogue.py` with subcategory, field-type
  and min-coverage filters, dataset-field navigation, compatibility evidence
  report, and richer quality inspection (duplicate datasets/fields, missing
  descriptions, field conflicts, unverified compatibility, incomplete
  configurations).
- Extended `scripts/research_catalogue.py` with `navigate`, `evidence`, and
  optional category/platform/priority integration in `build`.

### Dataset priority (Phase 4)
- Added `dataset_intelligence/priority.py` + `scripts/dataset_priority.py`
  + tests; generated `knowledge/research_catalogue/dataset_priority.json`
  for 75 datasets. Category metadata takes precedence over description
  keyword matching. Scores explicitly not alpha performance.

### Field Scout (Phase 6)
- Added `field_scout/scout.py` + `scripts/field_scout.py` + tests; generated
  `knowledge/research_catalogue/field_scout_results.json` for 1052 fields.

### Hypothesis engine (Phase 7)
- Added `hypothesis_engine/engine.py` + `scripts/generate_hypotheses.py` +
  tests; generated `knowledge/hypotheses/hypotheses.json` (7 hypotheses,
  3 families skipped for missing verified fields).

### Expression intelligence (Phase 8)
- Added operator parser/index (`operators.py`, 103 operators), AST-based
  Fast Expression validator (`validator.py`), operator-verified templates
  (`templates.py`), `scripts/validate_expression.py`, and tests.

### Alpha research + ledger (Phases 9–10)
- Upgraded `ledger.py` with migration-safe extended schema, append-only
  `experiment_events`, duplicate-fingerprint reuse without overwrite, human
  authorization helper (no submission).
- Added `alpha_research/engine.py` + `scripts/alpha_research.py` + tests;
  stored 7 validated candidates (`simulation_status=not_submitted`).
- Migrated `experiments/brain_research.db` (backup:
  `experiments/brain_research.db.pre_phase9.bak`).

### Analytics + reporting (Phases 11–12)
- Added pure performance metrics module (`analytics/metrics.py`) + tests.
- Added reporting module + `scripts/generate_reports.py` + tests; generated
  8 reports in `reports/`.

### Documentation
- Added `docs/PROJECT_AUDIT.md`, `docs/ARCHITECTURE.md`,
  `docs/RESEARCH_DATA_DICTIONARY.md`, `docs/INGESTION_STATUS.md`,
  `docs/PROJECT_ROADMAP.md`, `docs/CHANGELOG.md`, `docs/TODO.md`.

### Safety
- Simulation submission remains disabled (`simulation_policy.enabled: false`,
  no submission code paths introduced).
- No credentials logged; no Persona login triggered.

## 2026-12-31 — Phase 2 controlled simulation engine (implemented, disabled, mocked-only)

### Policy and adapter
- Added `simulation/exceptions.py` with explicit exception types for disabled
  policy, dry-run, confirmation, queue rejection, duplicates, submission
  limits, HTTP 429, auth expiry, ambiguous submission, polling/network,
  malformed responses, alpha details unavailable, and polling timeout.
- Added `simulation/policy.py` with target keys
  (`enabled`, `dry_run`, `max_submissions_per_run`, `max_concurrent_simulations`,
  validation/compatibility/fingerprint requirements, submission/alpha/live
  flags, polling interval/max wait), legacy key compatibility, and research
  filter loading. `allow_alpha_submission` / `allow_live_trading` must stay
  false.
- Replaced `brain_api.py` stub with verified protocol adapter
  `BrainSimulationAdapter`: validates `REGULAR` payloads, `POST /simulations`
  (201 + Location), `GET /simulations/<id>` (progress/Retry-After/terminal
  statuses), `GET /alphas/<id>` (`is` metrics), sanitized response metadata,
  and no credential/cookie logging. POST requests are never retried.
- Updated `config/research.yaml` simulation policy schema while remaining
  `enabled: false`, `dry_run: true`, `allow_automatic_submission: false`.

### Queue, runner, monitoring, results, feedback
- Added `simulation/queue.py`: candidate re-validation, field compatibility
  evidence, fingerprint integrity/uniqueness, local queue persistence,
  per-run/daily/concurrency limit accounting, pause/resume state.
- Added `simulation/runner.py`: dry-run preview with no network/mutation;
  live submission gated by policy + saved session + explicit
  `--confirm-live`; ambiguous POST marks job `ambiguous` and is never retried;
  429/auth expiry stop safely; 400 rejection marks job failed.
- Added `simulation/monitor.py`: conservative polling honoring `Retry-After`
  and max wait; handles 429/auth expiry/network errors; terminal failures
  become `ERROR`; alpha details unavailability keeps job pending.
- Added `simulation/results.py`: immutable one-result-per-job storage,
  metric extraction from API `is` only, missing metrics preserved as `None`,
  classification (`SIMULATED`, `PROMISING`, `NEEDS_IMPROVEMENT`, `REJECTED`,
  `ERROR`).
- Added `simulation/feedback.py`: evidence-linked research feedback derived
  from stored results only.

### Ledger and OP tagging
- Extended `ledger.py` migration-safely with `experiment_tags`,
  `simulation_jobs`, `simulation_results`, and `simulation_state`;
  `experiment_tags` backfills legacy `tagged` events to canonical uppercase
  tags without deleting events.
- Backed up ledger before Phase 2 migration:
  `experiments/brain_research.db.pre_phase2.bak`.
- Preserved experiment #8 expression, fingerprints, and existing events; OP
  tag canonically recorded as `OP`.

### CLIs and local preparation
- Added `scripts/simulation_queue.py` (`inspect`, `add --experiment-id 8`,
  `pause`, `resume`, `tag`, `list-tag`).
- Added `scripts/run_simulations.py` (`--dry-run`, `--max-submissions`,
  `--confirm-live`).
- Added `scripts/monitor_simulations.py` (`--once`, job selection, max wait).
- Added `scripts/simulation_report.py`; wrote local
  `reports/simulation_report.md`.
- Queued experiment #8 locally as simulation job 1 (`queued`, no network
  call) and verified dry-run preview for its exact proposed payload.

### Tests and documentation
- Added 51 mocked tests in `tests/test_simulation_policy_adapter.py`,
  `tests/test_simulation_queue_runner.py`,
  `tests/test_simulation_monitor.py`; full suite: **193 passed**.
- Added `docs/SIMULATION_ENGINE.md`, `docs/SIMULATION_SAFETY.md`; updated
  `docs/ARCHITECTURE.md`, `docs/PROJECT_ROADMAP.md`, `docs/TODO.md`.

### Safety
- No live BRAIN simulation call, alpha submission, or trading/deployment was
  performed. Simulation mode remains disabled/dry-run pending explicit user
  approval of proposed live config and first payload.
