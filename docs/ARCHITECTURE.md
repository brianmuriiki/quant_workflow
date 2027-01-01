> **Autonomous Engine Status (2027-01-01):** Unattended autonomous research
> and simulation is now **enabled** in `config/research.yaml` (`enabled: true`,
> `dry_run: false`, `allow_automatic_submission: true`,
> `require_human_approval: false`, `autonomous.enabled: true`). Alpha submission
> (`allow_alpha_submission: false`) and live trading (`allow_live_trading: false`)
> remain hard-disabled. See `src/brain_research/autonomous/` and `README.md`.

# Architecture

## Module boundaries

```
config/research.yaml                  Profiles (CHN/ASI), requested regions, alpha_generation, autonomous sim policy
knowledge/                            Canonical local caches & catalogues
experiments/brain_research.db         SQLite experiment ledger
reports/                              Generated Markdown reports

src/brain_research/
  authentication.py                   Saved-cookie session reuse, Persona-capable login
  brain_api.py                        BRAIN API adapter: dry-run guard + verified simulation protocol
  config.py                           YAML config/profile loading
  metadata.py                         Cached /operators, /data-categories discovery
  fingerprint.py                      simulation_fingerprint(expression, settings)
  ledger.py                           Extended experiment ledger, events, tags, simulation tables
  regional_intelligence.py            Evidence-labelled region/universe status + read-only OPTIONS discovery
  synchronization/                    Platform capability snapshots, multi-region sync plan and full sync orchestration
  dataset_intelligence/
    datasets.py                       Dataset normalize/merge/search/validate
    categories.py                     Category intelligence catalogue
    priority.py                       Transparent dataset research priority scoring
  field_intelligence/fields.py        Field normalize/merge/search/validate (atomic save)
  ingestion/
    datasets.py                       Interruption-safe per-page dataset ingestion
    fields.py                         Interruption-safe per-page field ingestion
  relationship_intelligence/          Dataset-field relationships, orphan detection
  research_catalogue/catalogue.py     Unified build/validate/inspect/search/navigation
  field_scout/scout.py                Metadata/relevance/coverage/compat scoring
  hypothesis_engine/engine.py         A–J multi-field hypothesis generation (strict 2/3 distinct fields)
  expression_intelligence/
    operators.py                      Operator catalogue parsing & index (103 ops)
    validator.py                      Fast Expression parser/validator + fingerprint + distinct-field rule
    templates.py                      Operator-verified 2/3-field expression templates
  alpha_research/engine.py            Candidate preparation + strict field/config validation + ledger recording
  simulation/
    exceptions.py                     Explicit policy/API/queue/monitoring exception types
    policy.py                         Simulation policy loading + research filters
    queue.py                          Candidate validation, fingerprint uniqueness, limits, pause/resume
    runner.py                         Dry-run preview + guarded live submission (no POST retries)
    monitor.py                        Conservative polling, Retry-After, result ingestion
    results.py                        Immutable result storage, metric extraction, classification
    feedback.py                       Evidence-linked research feedback from stored results
  analytics/metrics.py                Pure performance metric functions
  autonomous/
    orchestrator.py                   Persistent loop, sync rotation, drain-on-target, integrity/restriction stops, JSONL logging
    generator.py                      Feedback-steered 2/3-field generation + dynamic AST-safe operator synthesis
    feedback.py                       Result feedback by region/family/operator-combo/decay/neutralization/field-set
    status.py                         Live qualifying_alphas_found / 10 counter and health reporting
  simulation/qualification.py         Strict Sharpe > 2.2 & Fitness > 1.0 qualification + platform check extraction
  hypothesis_optimization/
    hypothesis_registry.py            SQLite hypothesis/experiment/failure/repair/cross-region/RAA tables
    hypothesis_generator.py           UNDERUTILISED & mixed 2/3-field hypothesis generation
    expression_generator.py           Distinct mathematical expression blueprints (<= 8 BRAIN ops)
    variation_engine.py               Novelty scoring, canonical AST dedup, experiment matrices
    failure_diagnosis.py              Categories A–E failure diagnosis from real errors/checks
    repair_engine.py                  Targeted repair proposals (strict 2/3 fields & <= 8 ops)
    experiment_selector.py            Global fair 4-slot priority selector (repair > xr > raa > var > init)
    cross_region.py                   Verified multi-region compatibility & generalization classification
    region_agnostic.py                Honest RAA eligibility verification (never mislabels single-region)
    submission_readiness.py           SIMULATED -> PERFORMANCE_QUALIFIED -> BRAIN_CHECKS_PASSED -> SUBMISSION_ELIGIBLE -> SUBMITTED
    hypothesis_manager.py             10-state lifecycle manager & dashboard metrics
    optimization_engine.py            End-to-end hypothesis-first orchestrator on existing ledger
    loop.py                           Per-cycle step that connects the engine to autonomous/orchestrator.py
  reporting/reports.py                Markdown report generation
```

## Data flow

1. **Ingestion** → raw API payloads cached under
   `knowledge/fields/catalogues/raw/...`; normalized catalogues in
   `knowledge/fields/*.json`. Dataset and field ingestion merge and atomically
   persist after every processed page; statuses: `in_progress`, `rate_limited`,
   `failed`, `partial`, `completed`. Cached pages are reused without API
   calls and do not consume the `max_pages` (new API pages) budget.
2. **Regional intelligence and sync** classifies every requested region
   (`verified`, `metadata_only`, `unchecked`, `unsupported`,
   `temporarily_unavailable`) from recorded catalogue/metadata evidence.
   Local `synchronize()` makes zero network calls; optional read-only
   `OPTIONS /simulations` discovery and full metadata/dataset/field sync
   require an authenticated session and stop on the first error. Requested
   region aliases are normalized (`Twn` -> `TWN`). Snapshot files live under
   `knowledge/platform/` (`regional_intelligence.json`, `sync_status.json`,
   `regions.json`, `universes.json`, `delays.json`).
3. **Unified catalogue** joins dataset catalogue, field catalogue,
   relationships (dataset-field IDs), optional category catalogue, platform
   compatibility and dataset priority. Dataset compatibility and field
   compatibility remain separate evidence sources.
4. **Dataset priority** scores datasets using transparent components
   (research relevance bucket, metadata completeness, coverage, declared
   field size, observed configuration compatibility, exploration gap).
   Platform `valueScore` is retained as metadata only.
5. **Field Scout** scores fields with five explained components
   (metadata quality, research relevance, coverage, compatibility evidence,
   exploration priority). Scores are explicitly NOT alpha predictions.
6. **Hypothesis engine** selects actual verified fields and catalogued
   operators only; families A–J; families lacking evidence are skipped, not
   invented. Phase 2 templates combine exactly 2 or 3 distinct fields,
   de-duplicate expressions and field sets, and record field-count compliance.
7. **Expression intelligence** parses Fast Expression into an AST, validates
   syntax, unknown operators/fields, arity/named args, field-type advisories
   and computes deterministic fingerprints. Optional strict rule rejects 1
   or 4+ distinct fields; duplicate field references count once. The user's
   expression is never modified.
8. **Alpha research preparation** turns hypotheses into validated/rejected
   candidates with strict 2/3-field validation and verified compatibility
   evidence, then stores them in SQLite. Preparation never submits
   simulations.
9. **Ledger** stores reproducibility columns, unique fingerprints and
   append-only `experiment_events`. Identical fingerprints reuse existing
   rows without overwriting history. `simulation_authorized` requires an
   explicit human attestation via `authorize_simulation()` and still never
   submits. Phase 2 adds migration-safe `experiment_tags`, `simulation_jobs`,
   `simulation_results`, and `simulation_state` tables; legacy `tagged`
   events are backfilled into canonical uppercase tags without deleting
   events.
10. **Simulation queue** (`simulation/queue.py`) re-validates candidates
    against local field/operator catalogues, the strict 2/3 distinct-field
    rule, verified field compatibility, and verified regional configuration
    evidence; enforces unique fingerprints and prevents duplicate active jobs;
    tracks per-batch/per-run/daily/concurrency limits (global cap 4) plus
    pause/resume state. Queueing is local only.
11. **Simulation runner** (`simulation/runner.py`) previews queued payloads
    in dry-run mode with no network access. Live submission requires
    `enabled=true`, `dry_run=false`, `allow_automatic_submission=true`, a
    valid saved session, explicit `--confirm-live`, and passing all limits.
    `POST /simulations` is attempted at most once; ambiguous outcomes mark the
    job `ambiguous`, record `SUBMISSION_UNKNOWN` evidence, and are never
    automatically resubmitted.
12. **Simulation monitor** (`simulation/monitor.py`) polls
    `GET /simulations/<id>`, honors `Retry-After` and configured
    `max_wait_seconds`, stops on HTTP `429`/auth expiry, records polling
    network errors without failing the job, and reads
    `GET /alphas/<id>` for metrics. Terminal failures become `ERROR`
    results; missing metrics stay `None` and are listed as missing.
13. **Result classification and feedback** (`simulation/results.py`,
    `simulation/feedback.py`) classify stored results as `SIMULATED`,
    `PROMISING`, `NEEDS_IMPROVEMENT`, `REJECTED`, or `ERROR` against
    aspirational research filters and produce evidence-linked feedback from
    stored results only, grouped by region/universe/configuration.
14. **Analytics** provides pure metric computations from supplied records
    only (no fabricated simulation results), semantically separate from
    metadata scores.
15. **Reporting** renders local artefacts into `reports/`; includes regional
    intelligence, sync status, field-rule compliance, and concurrency
    evidence. Simulation reporting via `scripts/simulation_report.py` writes
    the requested report path (e.g. `reports/simulation_report.md`).

## Safety invariants

- `simulation_policy.enabled: false`, `dry_run: true`,
  `allow_automatic_submission: false` in config; simulation mode stays
  disabled until the user explicitly changes configuration.
- Phase 2 policy enforces 2/3 distinct fields per expression and a global
  max concurrency of 4 (configurable) plus batch/run/day caps.
- Regional evidence statuses are never upgraded without actual evidence;
  absence of cached evidence is not treated as `unsupported`.
- `allow_alpha_submission: false`, `allow_live_trading: false` are validated
  as hard prohibitions; alpha submission/deployment are not implemented.
- Dry-run and policy gates make no network calls. Live submission requires
  explicit confirmation and an authenticated saved session.
- HTTP 429/auth expiry stop ingestion, submission, and monitoring; POST
  requests are never retried; ambiguous POST results require human
  verification.
- Polling honors `Retry-After` and max wait; polling network errors preserve
  the job for later safe polling.
- Cached payloads are preserved; catalogue writes are atomic; ledger
  migrations never delete experiments, events, tags, or backups.
- Credentials only via environment/`.env`; never logged or stored in JSON or
  sanitized API metadata.

See `docs/SIMULATION_ENGINE.md` and `docs/SIMULATION_SAFETY.md` for details.
