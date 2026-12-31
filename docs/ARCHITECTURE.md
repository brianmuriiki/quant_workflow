# Architecture

## Module boundaries

```
config/research.yaml                  Profiles (CHN/ASI) + disabled simulation policy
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
  synchronization/                    Platform capability snapshots & validation
  dataset_intelligence/
    datasets.py                       Dataset normalize/merge/search/validate
    categories.py                     Category intelligence catalogue
    priority.py                       Transparent dataset research priority scoring
  field_intelligence/fields.py        Field normalize/merge/search/validate (atomic save)
  ingestion/
    datasets.py                       Cached read-only dataset pagination
    fields.py                         Interruption-safe per-page field ingestion
  relationship_intelligence/          Dataset-field relationships, orphan detection
  research_catalogue/catalogue.py     Unified build/validate/inspect/search/navigation
  field_scout/scout.py                Metadata/relevance/coverage/compat scoring
  hypothesis_engine/engine.py         A–J family hypothesis generation
  expression_intelligence/
    operators.py                      Operator catalogue parsing & index (103 ops)
    validator.py                      Fast Expression parser/validator + fingerprint
    templates.py                      Operator-verified expression templates
  alpha_research/engine.py            Candidate preparation + ledger recording
  simulation/
    exceptions.py                     Explicit policy/API/queue/monitoring exception types
    policy.py                         Simulation policy loading + research filters
    queue.py                          Candidate validation, fingerprint uniqueness, limits, pause/resume
    runner.py                         Dry-run preview + guarded live submission (no POST retries)
    monitor.py                        Conservative polling, Retry-After, result ingestion
    results.py                        Immutable result storage, metric extraction, classification
    feedback.py                       Evidence-linked research feedback from stored results
  analytics/metrics.py                Pure performance metric functions
  reporting/reports.py                Markdown report generation
```

## Data flow

1. **Ingestion** → raw API payloads cached under
   `knowledge/fields/catalogues/raw/...`; normalized catalogues in
   `knowledge/fields/*.json`. Field ingestion merges and atomically persists
   after every processed page; statuses: `in_progress`, `rate_limited`,
   `failed`, `partial`, `completed`. Cached pages are reused without API
   calls and do not consume the `max_pages` (new API pages) budget.
2. **Unified catalogue** joins dataset catalogue, field catalogue,
   relationships (dataset-field IDs), optional category catalogue, platform
   compatibility and dataset priority. Dataset compatibility and field
   compatibility remain separate evidence sources.
3. **Dataset priority** scores datasets using transparent components
   (research relevance bucket, metadata completeness, coverage, declared
   field size, observed configuration compatibility, exploration gap).
   Platform `valueScore` is retained as metadata only.
4. **Field Scout** scores fields with five explained components
   (metadata quality, research relevance, coverage, compatibility evidence,
   exploration priority). Scores are explicitly NOT alpha predictions.
5. **Hypothesis engine** selects actual verified fields and catalogued
   operators only; families A–J; families lacking evidence are skipped, not
   invented.
6. **Expression intelligence** parses Fast Expression into an AST, validates
   syntax, unknown operators/fields, arity/named args, field-type advisories
   and computes deterministic fingerprints. The user's expression is never
   modified.
7. **Alpha research preparation** turns hypotheses into validated/rejected
   candidates and stores them in SQLite. Preparation never submits
   simulations.
8. **Ledger** stores reproducibility columns, unique fingerprints and
   append-only `experiment_events`. Identical fingerprints reuse existing
   rows without overwriting history. `simulation_authorized` requires an
   explicit human attestation via `authorize_simulation()` and still never
   submits. Phase 2 adds migration-safe `experiment_tags`, `simulation_jobs`,
   `simulation_results`, and `simulation_state` tables; legacy `tagged`
   events are backfilled into canonical uppercase tags without deleting
   events.
9. **Simulation queue** (`simulation/queue.py`) re-validates candidates
   against local field/operator catalogues and compatibility evidence,
   enforces unique candidate fingerprints, and tracks per-run/daily/
   concurrency limits plus pause/resume state. Queueing is local only.
10. **Simulation runner** (`simulation/runner.py`) previews queued payloads
    in dry-run mode with no network access. Live submission requires
    `enabled=true`, `dry_run=false`, `allow_automatic_submission=true`, a
    valid saved session, explicit `--confirm-live`, and passing all limits.
    `POST /simulations` is attempted at most once; ambiguous outcomes mark the
    job `ambiguous` and are never automatically resubmitted.
11. **Simulation monitor** (`simulation/monitor.py`) polls
    `GET /simulations/<id>`, honors `Retry-After` and configured
    `max_wait_seconds`, stops on HTTP `429`/auth expiry, records polling
    network errors without failing the job, and reads
    `GET /alphas/<id>` for metrics. Terminal failures become `ERROR`
    results; missing metrics stay `None` and are listed as missing.
12. **Result classification and feedback** (`simulation/results.py`,
    `simulation/feedback.py`) classify stored results as `SIMULATED`,
    `PROMISING`, `NEEDS_IMPROVEMENT`, `REJECTED`, or `ERROR` against
    aspirational research filters and produce evidence-linked feedback from
    stored results only.
13. **Analytics** provides pure metric computations from supplied series only
    (no fabricated simulation results), semantically separate from metadata
    scores.
14. **Reporting** renders local artefacts into `reports/`; simulation
    reporting via `scripts/simulation_report.py` writes
    `reports/simulation_report.md`.

## Safety invariants

- `simulation_policy.enabled: false`, `dry_run: true`,
  `allow_automatic_submission: false` in config; simulation mode stays
  disabled until the user explicitly changes configuration.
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
