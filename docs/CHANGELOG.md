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

## 2027-01-01 — Phase 2 multi-region automated research/simulation extension

### Regional intelligence and sync
- Added `regional_intelligence.py` with canonical region normalization
  (`Twn` -> `TWN`, aliases, dedup), DRF-style `OPTIONS /simulations` parsing,
  evidence aggregation, atomic save/load, bounded read-only 429/5xx retry,
  universe probing, and evidence statuses `verified`, `metadata_only`,
  `unchecked`, `unsupported`, `temporarily_unavailable`.
- Added `scripts/regional_intelligence.py` and generated
  `knowledge/platform/regional_intelligence.json` (12 requested regions:
  CHN/ASI verified from recorded observations; 10 metadata_only; TWN
  unchecked; 0 unsupported). Absence of evidence is never recorded as
  unsupported.
- Extended `synchronizer.py` to write evidence-based regional, region,
  universe, delay, compatibility, and sync-status snapshots locally with zero
  network calls, plus optional gated read-only OPTIONS discovery.
- Added `synchronization/multi_region.py`: evidenced sync plans, bounded
  metadata/dataset/field sync, interruption-safe page accounting, sync stop
  reasons, and full read-only orchestration (`scripts/sync_platform.py
  --full-sync`). Local sync confirmed 1,058 fields, 75 datasets, 103
  operators, 17 categories.
- Extended dataset ingestion with per-page atomic persistence, cache reuse,
  bounded API pages, continuation, and 429 progress preservation.

### Strict generation and simulation guards
- Added 2/3-field operator-verified templates and rewrote hypothesis
  generation to use exactly 2 or 3 distinct fields, unique expressions and
  unique field sets, with explicit skip reasons when verified fields are
  insufficient.
- Validator now reports `distinct_field_count`, `field_count_rule`,
  `field_count_compliant`, and rejects 1-field or 4+-field expressions under
  `2_or_3` (duplicate references count once). Legacy default remains
  unrestricted for archived expressions.
- Alpha preparation supports strict field-count and verified-compatibility
  validation; generated strict artifacts (`chn_top2000u_strict_hypotheses.json`,
  `asi_minvol1m_strict_hypotheses.json`) without overwriting historical files.
- Policy supports `max_submissions_per_batch`, `require_verified_fields`,
  `require_compatible_configuration`, `prevent_duplicate_active_jobs`,
  `require_two_or_three_fields`, `use_submission_unknown_state`; config
  defaults remain disabled/dry-run with max concurrency 4 and caps 5/5/20.
- Queue enforces strict field rule, verified field evidence, verified
  regional configuration, duplicate active prevention, and batch limits.
  Runner enforces global 4-concurrency/batch limits and records
  `SUBMISSION_UNKNOWN` evidence on ambiguous POST results while preserving
  DB `ambiguous` status and never auto-resubmitting.

### Analytics, reporting, tests, docs
- Added dimension grouping (`summarize_by_dimension`), feedback by
  region/universe/configuration, `concurrency_evidence()`, and Markdown
  reports for regional intelligence, sync status, field-rule compliance, and
  concurrency evidence. Updated `scripts/simulation_report.py` and
  `scripts/generate_reports.py`.
- Added `tests/test_phase2_multi_region.py` (19 mocked/local tests covering
  regional parsing/evidence/retries, sync stop-on-429, dataset page
  persistence, strict generation/alpha/queue rejection, verified compatibility,
  global 4-concurrency, batch limits, ambiguous/`SUBMISSION_UNKNOWN`,
  analytics/feedback/reporting, full sync orchestration). Full suite: **214
  passed**, no live BRAIN calls.
- Reconciled `README.md`, `howtouse.md`, and `docs/` with current
  disabled/dry-run config, strict 2/3 fields, 4 concurrency, regional
  evidence states, and preserved historical ledger/backups.


## 2027-01-01 — Autonomous Research & Simulation Engine

- **Config enabled for unattended research**: `simulation_policy` in
  `config/research.yaml` now sets `enabled: true`, `dry_run: false`,
  `allow_automatic_submission: true`, `require_human_approval: false`,
  `max_concurrent_simulations: 4`, `max_qualifying_alphas: 10`,
  `target_sharpe: 2.2`, `target_fitness: 1.0`,
  `allowed_distinct_field_counts: [2, 3]`. Alpha submission and live trading
  remain hard-disabled.
- **Bug fixes**:
  - `autonomous/orchestrator.py`: fixed `except QueueRejectionError` so it no
    longer wrongly quarantines the next innocent queued job after
    `run_simulations()` already quarantined the offending job; added hot-reload
    of `field_catalogue` and `regional_intelligence` after a live sync cycle.
  - `autonomous/generator.py`: removed dead `_family_pool` and redundant
    `rotated_families` assignment; added `field_count_distribution` (`2`/`3`)
    reporting; deprioritized `failed_field_sets` so untried field pairs are
    explored first.
  - `autonomous/feedback.py`: removed dead `region_metric` and placeholder
    expression; added `by_family` hypothesis-family statistics parsed from
    experiment notes.
  - `synchronization/synchronizer.py`: when `discover=False`, reuse persisted
    `knowledge/platform/simulation_options.json` (`cached_authenticated_options_schema`)
    instead of downgrading live OPTIONS evidence to `metadata_only`.
  - `scripts/run_autonomous_research.py`: added `--stop`, `--resume`,
    `--status`, and default-to-`run` CLI shortcuts alongside subcommands.
  - `scripts/simulation_report.py`: added live `qualifying_alphas_found / 10`
    qualification progress section.
- **Zero-network ASI cache replay**: replayed existing cached
  `ASI_MINVOL1M_D1` raw pages into normalized catalogues (fresh backups
  `dataset_catalogue.json.pre_asi_cache_replay.bak` and
  `field_catalogue.json.pre_asi_cache_replay.bak` preserved):
  datasets `75 -> 181` (+106), fields `1058 -> 1769` (+711 across 16 ASI
  datasets), rebuilt `unified_catalogue.json` (valid, 1,769 relationships),
  refreshed local snapshots with zero network calls.
- **Tests**: added `tests/test_autonomous_engine.py` covering strict 2/3-field
  AST validation, OPTIONS discovery & unsupported TWN, strict qualification
  thresholds & missing metrics, fair scheduling & 4-job concurrency, 10-alpha
  target detection & stop, HTTP 429 / auth expiry / ambiguous submission stops,
  orphaned `submitting` recovery, `QueueRejectionError` quarantine regression,
  generator field-count distribution, and CLI shortcuts. Full suite: **223 passed**.


## 2027-01-01 — Hypothesis optimization in the autonomous loop

- Each cycle the loop learns from finished simulations, then fills up to
  `hypothesis_optimization.max_open_candidates` (default 4) queue places with
  repairs, regional tests, further expressions and new hypotheses. The template
  generator fills the rest. Queue validation, daily caps, dry run and the
  concurrency limit apply unchanged. Set `enabled: false` to turn it off.
- Hypotheses whose best in-sample Sharpe stays below `min_sharpe_to_continue`
  (default 1.0) stop after their initial expressions. Hypotheses with a
  qualifying alpha stop after their regional tests.
- An alpha that fails the loop's own rules, such as the test period, is no
  longer marked `SUBMISSION_READY` by the hypothesis registry.
- New hypotheses rotate through the field patterns and mix datasets.
- `max_variations_per_hypothesis`, `max_repairs_per_hypothesis`,
  `max_cross_region_targets` and the two `enable_*_validation` settings under
  `hypothesis_optimization` now take effect.

## 2027-01-01 — Idea family limit

- At most `autonomous.max_open_candidates_per_family` (default 2, `0` disables)
  candidates of one idea family can be queued or running at a time. Without it
  the top-ranked family filled the whole queue.

## 2027-01-01 — Hypothesis repair fixes

- **Lookback repairs change only lookback windows.** They used to rewrite the
  last number of any call, so `signed_power(x, 2)` became `signed_power(x, 7)`,
  and they missed windows followed by another argument. Windows are now found
  through the operator catalogue's `d` parameter.
- **Repairs keep their settings.** `hypothesis_repairs` stores the parent's and
  the repair's settings, and the repair report lists what changed. Existing
  databases get the columns automatically; older repairs show `not recorded`.
- **Decay and no-op repairs**: a decay of 0 is no longer treated as 4, repairs
  never lower a decay above 20, and repairs identical to their parent are
  dropped.

## 2027-01-01 — Loop safety and alpha evidence

- **`BRAIN_DRY_RUN` now works** (environment or `.env`): when true, nothing is
  submitted or polled even if the config is live. It can never turn live mode
  on. **A `.env` copied from `.env.example` contains `BRAIN_DRY_RUN=true`; set
  it to `false` to keep running live.**
- **Single instance**: a second loop now exits without touching the running
  one's status or pending stop request, and taking the lock is atomic.
- **Daily cap**: the loop keeps collecting running simulations and requested
  checks before stopping with `limit_reached`.
- **Catalogue sync**: bounded passes continue through all datasets of a
  configuration instead of repeating the first ones, and a configuration that
  returns no fields no longer blocks the rotation.
- **Stricter qualification** (`simulation_policy`):
  - `require_correlation_checks`: for alphas that otherwise qualify, the loop
    calls `GET /alphas/<id>/check` (read-only) and waits for the self-correlation
    result, and production correlation when BRAIN lists it.
  - `test_period: P1Y` and `min_test_sharpe: 1.0`: simulations hold back the last
    year, and its Sharpe must exceed the minimum. Results simulated without a
    test period no longer qualify.

## 2027-01-01 — Loop reliability fixes

- **Stuck jobs**: a simulation with no final state after
  `autonomous.max_job_runtime_seconds` (default 3600) is marked `failed` with
  error code `stalled` and frees its slot. This requires an answer from BRAIN
  after the deadline, so downtime or an outage never discards a finished
  simulation. No result is invented and nothing is resubmitted.
- **Polling order**: pending jobs are polled least recently checked first, so a
  job that always errors no longer blocks the jobs behind it.
- **Interrupted ingestion**: a job whose result was stored before a crash is now
  closed on the next poll instead of holding its slot forever.
- **Catalogue sync**: HTTP 429 and 401/403 during sync now stop the loop before
  it submits. Other sync errors are logged as `sync_error`.
- **Unclear submissions**: added `scripts/simulation_queue.py reconcile` to
  resolve `ambiguous` and `stalled` jobs after checking them on BRAIN.

## 2027-01-01 — Hypothesis-Driven Alpha Optimization, Error Repair & Complexity Limits

- **Strict complexity limits enforced globally**:
  - Exactly **2 or 3 distinct verified data fields** (`field_count_rule="2_or_3"`).
  - At most **8 verified BRAIN operator function calls** in the AST
    (`max_operators=8`; raw infix `+`, `-`, `*`, `/` syntax aliases are not
    counted against `max_operators`).
  - Added `canonical_ast_fingerprint()` and `ast_operator_sequence()` in
    `expression_intelligence/validator.py`.
  - Updated `config/research.yaml` (`alpha_generation`, `expression_validation`,
    `hypothesis_optimization`, `simulation_policy.max_operators: 8`),
    `simulation/policy.py`, `simulation/queue.py`, `alpha_research/engine.py`,
    `autonomous/generator.py`, `scripts/alpha_research.py`, and
    `scripts/validate_expression.py`.
  - Simplified 10 legacy triple templates in `expression_intelligence/templates.py`
    and 3-field synthesis in `autonomous/generator.py` to stay `<= 8` BRAIN ops.
- **New `src/brain_research/hypothesis_optimization/` package** (12 modules):
  `hypothesis_registry.py`, `hypothesis_generator.py`,
  `expression_generator.py`, `variation_engine.py`, `failure_diagnosis.py`,
  `repair_engine.py`, `experiment_selector.py`, `cross_region.py`,
  `region_agnostic.py`, `submission_readiness.py`, `hypothesis_manager.py`,
  `optimization_engine.py`.
- **Tightened submission-readiness**: `BRAIN_CHECKS_PASSED` requires
  `len(failed_checks) == 0` **and** `len(pending_checks) == 0`.
- **Reports**: added `scripts/hypothesis_report.py` generating all 7 reports
  (`hypothesis_optimization_report.md`, `expression_diversity_report.md`,
  `error_diagnosis_report.md`, `automatic_repair_report.md`,
  `cross_region_comparison_report.md`, `region_agnostic_report.md`,
  `submission_readiness_report.md`).
- **Backups created**: `config/research.yaml.pre_hyp_opt.bak`,
  `experiments/brain_research.db.pre_hyp_opt.bak`.
- **Tests**: added `tests/test_hypothesis_optimization.py` covering 2f/8op,
  3f/8op, 1f reject, 4f reject, 9op reject, arithmetic alias handling,
  queue/cross-region/RAA blocking, canonical AST dedup, failure diagnosis,
  targeted repair, submission readiness, global selector, lifecycle, and all
  7 reports.

## 2027-01-01 — Candidate validity fixes

- **Grouping keywords are no longer data fields**: after USA `pv1` was synced,
  `subindustry`, `industry`, `sector`, etc. matched the catalogue first, so they
  counted toward the 2/3-field rule and every CHN/ASI candidate was rejected for
  missing field compatibility. `validate_expression` now checks them first.
- **Failed platform checks block qualification**: a result with any BRAIN check
  at `FAIL` no longer counts toward `max_qualifying_alphas`. Pending checks are
  still reported and do not block.
- **VECTOR fields must be reduced**: using one outside a `vec_*` operator is now
  the validation error `vector_field_not_reduced` (previously advisory). The
  autonomous generator, hypothesis engine, and expression generator wrap VECTOR
  fields in `vec_avg` through the shared `field_term()` helper.
