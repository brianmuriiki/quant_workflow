# How to Use This Workflow

This repository is a local-first research workflow for WorldQuant BRAIN. It takes
you from metadata ingestion and field discovery through hypothesis generation,
Fast Expression validation, local experiment tracking, guarded simulation
submission/monitoring, and Markdown reporting.

**Canonical data lives locally:** JSON catalogues under `knowledge/`, the SQLite
ledger at `experiments/brain_research.db`, and generated reports under
`reports/`. All BRAIN API access goes through the project's authentication and
API adapters — never call the BRAIN API directly from ad-hoc scripts.

> **Current simulation state:** `config/research.yaml` has simulation
> **disabled and dry-run** (`enabled: false`, `dry_run: true`,
> `allow_automatic_submission: false`) with global max concurrency **4** and
> per-batch/per-run/per-day caps 5/5/20. Alpha submission and live trading
> remain hard-disabled. Phase 2 generation/queueing enforces exactly 2 or 3
> distinct data fields per expression. The ledger preserves earlier recorded
> live simulation history (6 completed jobs/results) but the Phase 2
> multi-region implementation and tests make no live BRAIN calls.

---

## 1. First-time setup

Prerequisites: Python 3.11+ and Git. OpenCode is optional for editing/research
assistance.

Run all commands from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env locally and add your BRAIN credentials.
# Never commit .env or paste its contents into chats, logs, or reports.

PYTHONPATH=src .venv/bin/python scripts/init_db.py
PYTHONPATH=src .venv/bin/python scripts/check_setup.py
PYTHONPATH=src .venv/bin/python -m pytest tests/ -q
```

`check_setup.py` prints the configured CHN and ASI profiles, API dry-run status,
and whether simulation is enabled.

Expected healthy test result: all tests pass. The test suite uses fakes and
mocks; it does not call the BRAIN network or require live credentials.

### `.env` keys

| Key | Purpose |
|---|---|
| `BRAIN_USERNAME` | BRAIN account username/email (keep local) |
| `BRAIN_PASSWORD` | BRAIN account password (keep local) |
| `BRAIN_BASE_URL` | API base URL; default `https://api.worldquantbrain.com` |
| `BRAIN_DRY_RUN` | `true` blocks all simulation submission and polling, whatever the config says. `false` or unset leaves the decision to `simulation_policy.dry_run` |

`.gitignore` excludes `.env`, `.env.*` (except `.env.example`), and `state/`.
Authenticated cookies are stored at `state/brain.cookies` with mode `0600`.
Never print, copy, or commit credentials or cookie files.

---

## 2. Configuration

Main config: `config/research.yaml`.

### Profiles

CHN and ASI are separate configured research profiles. `regions.requested`
lists 12 requested regions (CHN, ASI, USA, GLB, GBR, EUR, TWN, AMR, HKG, DEU,
IND, ALL) and normalizes `Twn` to `TWN`. Research tools still operate on **one
region/universe/delay configuration at a time**; keep catalogues, hypotheses,
and reports for each configuration separate. Only CHN and ASI have verified
configuration evidence in the local catalogues; other requested regions are
reported as `metadata_only` or `unchecked` until authenticated evidence exists.

`alpha_generation` in config sets the strict generation rule
(`min_distinct_fields: 2`, `max_distinct_fields: 3`,
`require_two_or_three_fields: true`, `require_verified_compatibility: true`,
`forbid_duplicate_field_sets: true`).

| Profile | Region | Default universe | Delay |
|---|---|---|---|
| `CHN` | `CHN` | `TOP2000U` | 1 |
| `ASI` | `ASI` | `TOP500` | 1 |

Notes:

- A hypothesis record can carry its own `region`, `universe`, and `delay` (for
  example `knowledge/hypotheses/asi_minvol1m_hypotheses.json` uses `ASI` /
  `MINVOL1M` / `D1`). Candidate preparation and simulation payloads use the
  per-hypothesis values, and fields must have compatibility evidence for that
  exact region/universe/delay combination.
- Do not assume a field or operator verified for CHN works for ASI (or vice
  versa). Verify coverage, type, region, universe, and delay.
- Ingestion caches are keyed by configuration, e.g.
  `knowledge/fields/catalogues/raw/fields/<REGION>_<UNIVERSE>_D<delay>/...`.

### Research targets

`targets` in `config/research.yaml` are aspirational research filters, not
platform submission rules:

```yaml
targets:
  sharpe_aspiration: 3.0
  fitness_aspiration: 2.0
  turnover_min: 0.02
  turnover_max: 0.35
  self_correlation_max: 0.70
  production_correlation_max: 0.65
```

### Simulation policy (current config)

```yaml
simulation_policy:
  enabled: false
  dry_run: true
  max_submissions_per_batch: 5
  max_submissions_per_run: 5
  max_submissions_per_day: 20
  max_concurrent_simulations: 4
  require_validated_expression: true
  require_compatible_fields: true
  require_verified_fields: true
  require_compatible_configuration: true
  require_unique_fingerprint: true
  prevent_duplicate_active_jobs: true
  require_two_or_three_fields: true
  use_submission_unknown_state: true
  allow_automatic_submission: false
  allow_alpha_submission: false
  allow_live_trading: false
  polling_interval_seconds: 10
  max_wait_seconds: 600
```

- `max_submissions_per_batch`, `max_submissions_per_run`,
  `max_submissions_per_day` (UTC day), and global
  `max_concurrent_simulations` (4) are enforced locally.
  `--max-submissions` can only lower the effective batch/run cap.
- Expressions must use exactly 2 or 3 distinct data fields; duplicate
  references count once. 1-field and 4+-field candidates are rejected.
- Region/universe/delay and fields must have verified compatibility evidence.
- `allow_alpha_submission: false` and `allow_live_trading: false` are hard
  prohibitions; alpha submission and trading deployment are not implemented.
- Live simulation requires all of: `enabled: true`, `dry_run: false`,
  `allow_automatic_submission: true`, the hard prohibitions above remaining
  false, a valid saved BRAIN session, and explicit `--confirm-live`.
- To work purely offline, pass `--dry-run` to `run_simulations.py` or keep
  `enabled: false` / `dry_run: true` in config. Queueing, validation reports,
  and simulation reports never require network access.

---

## 3. Repository map

| Path | What it holds |
|---|---|
| `config/research.yaml` | Profiles, aspirational targets, simulation policy |
| `.env` / `.env.example` | Local credentials template; `.env` is gitignored |
| `knowledge/fields/` | Dataset/field catalogues and raw ingestion caches |
| `knowledge/operators.md` | Local operator catalogue |
| `knowledge/hypotheses/` | Generated and custom hypothesis JSON files |
| `knowledge/research_catalogue/` | Unified catalogue, dataset priority, field scout results |
| `knowledge/platform/` | Platform compatibility snapshots |
| `experiments/brain_research.db` | Canonical SQLite ledger (experiments, events, tags, jobs, results) |
| `experiments/*.bak` | Point-in-time ledger backups — never delete or overwrite |
| `reports/` | Generated Markdown reports |
| `state/brain.cookies` | Saved BRAIN session (gitignored, mode `0600`) |
| `scripts/` | CLI entry points |
| `src/brain_research/` | Library implementation |

Many scripts insert `src` onto the path themselves, but using
`PYTHONPATH=src .venv/bin/python` consistently is recommended. If your venv is
activated, `.venv/bin/python` can be replaced with `python`.

---

## 4. Authenticate to BRAIN

```bash
PYTHONPATH=src .venv/bin/python scripts/authenticate.py
```

- If a saved session in `state/brain.cookies` is valid, it is reused with no
  login.
- Otherwise the script logs in with `BRAIN_USERNAME`/`BRAIN_PASSWORD`.
- If Persona verification is required, the script prints a verification URL and
  waits for you to complete verification in a browser, then press Enter. This is
  intentionally interactive; never automate or bypass CAPTCHA/biometric/Persona
  checks, and never run it in a non-interactive shell expecting it to finish.
- Re-run this command if a later step reports an expired/invalid session.
- Do not run `scripts/authenticate.py --help` (or the `probe_*` /
  `diagnose_platform.py` / `discover_metadata.py` scripts) expecting usage help;
  they authenticate immediately when executed. The other CLIs support standard
  `--help`.

Read-only scripts that need BRAIN access (ingestion, provenance checks,
`run_research.py`, live simulation, monitoring) call authentication themselves.
All local analysis/reporting tools do not.

---

## 5. End-to-end workflow

### Step 1 — Ingest datasets and fields (read-only, authenticated)

Datasets first, then fields for a dataset ID:

```bash
# CHN profile example
PYTHONPATH=src .venv/bin/python scripts/ingest_datasets.py \
  --region CHN --limit 25 --max-pages 1

PYTHONPATH=src .venv/bin/python scripts/ingest_fields.py \
  --region CHN --dataset analyst10 --limit 25 --max-pages 1

# ASI profile example (separate profile/cache)
PYTHONPATH=src .venv/bin/python scripts/ingest_fields.py \
  --region ASI --dataset analyst10 --limit 25 --max-pages 5
```

Flags:

| Flag | Meaning |
|---|---|
| `--region` | Region code, normalized (e.g. `Twn` -> `TWN`; default `CHN`) |
| `--universe` | Optional universe override when no profile exists for the region |
| `--delay` | Optional delay override (default from profile or 1) |
| `--dataset` | Dataset ID (required for `ingest_fields.py`) |
| `--limit` | Page size (default 25) |
| `--max-pages` | Maximum number of **new API pages** per run (default 1) |
| `--refresh` | Ignore/replace cached raw responses for fetched pages |

Behavior:

- Requires an authenticated session; stop on HTTP 429 or auth errors.
- Raw API responses are cached under `knowledge/fields/catalogues/raw/...`.
  Cached pages are reused without API calls and do not consume the `max_pages`
  budget.
- Both dataset and field ingestion persist after each page atomically and are
  interruption-safe; rerun to continue where they stopped.
- The printed line `Simulation submission: DISABLED` is a legacy label; these
  scripts never submit simulations.
- Field/dataset outputs are written to
  `knowledge/fields/dataset_catalogue.json` and
  `knowledge/fields/field_catalogue.json` (backups with `.bak` suffix exist and
  must be preserved).

Optional helper tools (local unless noted):

```bash
# Cached metadata discovery (authenticated on first run)
PYTHONPATH=src .venv/bin/python scripts/run_research.py [--refresh]

# Local platform sync/validation/regional intelligence (0 network calls)
PYTHONPATH=src .venv/bin/python scripts/sync_platform.py --sync
PYTHONPATH=src .venv/bin/python scripts/sync_platform.py --validate
PYTHONPATH=src .venv/bin/python scripts/sync_platform.py --discover
PYTHONPATH=src .venv/bin/python scripts/sync_platform.py --regional
PYTHONPATH=src .venv/bin/python scripts/sync_platform.py --plan
PYTHONPATH=src .venv/bin/python scripts/sync_platform.py --diff
PYTHONPATH=src .venv/bin/python scripts/regional_intelligence.py --write

# Explicit authenticated read-only live discovery/full sync (never submits)
PYTHONPATH=src .venv/bin/python scripts/sync_platform.py --discover-live
PYTHONPATH=src .venv/bin/python scripts/sync_platform.py --full-sync

# Category intelligence catalogue (local)
PYTHONPATH=src .venv/bin/python scripts/category_intelligence.py --build
PYTHONPATH=src .venv/bin/python scripts/category_intelligence.py --region ASI --level subcategory
```

`probe_datasets.py`, `probe_universes.py`, `diagnose_platform.py`, and
`discover_metadata.py` are read-only diagnostic scripts that authenticate
immediately; use them only when you intentionally want live metadata checks.

### Step 2 — Build and query the unified catalogue

All local; no network calls.

```bash
PYTHONPATH=src .venv/bin/python scripts/research_catalogue.py build
PYTHONPATH=src .venv/bin/python scripts/research_catalogue.py validate
PYTHONPATH=src .venv/bin/python scripts/research_catalogue.py inspect
PYTHONPATH=src .venv/bin/python scripts/research_catalogue.py search \
  --region ASI --query "analyst revision" --min-coverage 0.5
PYTHONPATH=src .venv/bin/python scripts/research_catalogue.py navigate \
  --dataset-id analyst10
PYTHONPATH=src .venv/bin/python scripts/research_catalogue.py evidence
```

The default unified output is
`knowledge/research_catalogue/unified_catalogue.json`. You can pass explicit
`--datasets`, `--fields`, `--categories`, `--platform`, `--priority`, and
`--output` paths to `build`.

### Step 3 — Prioritise datasets and scout fields (local)

Scores are transparent metadata/coverage/compatibility priorities, **not alpha
performance predictions**.

```bash
PYTHONPATH=src .venv/bin/python scripts/dataset_priority.py --region CHN --top 12
PYTHONPATH=src .venv/bin/python scripts/field_scout.py --region CHN --limit 0
PYTHONPATH=src .venv/bin/python scripts/field_scout.py --region ASI \
  --query "analyst estimates" --verified --limit 50 \
  --output knowledge/research_catalogue/field_scout_results_asi.json
```

Useful `field_scout.py` filters: `--query`, `--category`, `--subcategory`,
`--dataset-id`, `--field-type`, `--underutilized`, `--min-coverage`,
`--verified`, `--min-score`, `--limit` (`0` keeps all).

> **Avoid clobbering the other profile:** `dataset_priority.py` and
> `field_scout.py` use shared default output paths
> (`knowledge/research_catalogue/dataset_priority.json` and
> `field_scout_results.json`). When working on ASI alongside CHN, pass distinct
> `--output` paths (as in the example above) so one region does not overwrite
> the other's artefacts.

### Step 4 — Generate or author hypotheses

Generate metadata-grounded hypotheses (only verified fields/operators are used;
families without evidence are skipped, never invented):

```bash
# CHN-generated strict 2/3-field hypotheses (example distinct output path)
PYTHONPATH=src .venv/bin/python scripts/generate_hypotheses.py \
  --region CHN --max-fields 3 --d 20 --window 252 \
  --output knowledge/hypotheses/chn_top2000u_strict_hypotheses.json

# Keep ASI output separate; override universe when not the default profile
PYTHONPATH=src .venv/bin/python scripts/generate_hypotheses.py \
  --region ASI --universe MINVOL1M --delay 1 --max-fields 3 \
  --d 20 --window 252 \
  --output knowledge/hypotheses/asi_minvol1m_strict_hypotheses.json
```

Custom hypotheses can be written as JSON with this shape (see
`knowledge/hypotheses/asi_minvol1m_hypotheses.json` for real examples):

```json
{
  "generated_at": "2027-01-01T00:00:00+00:00",
  "region": "ASI",
  "universe": "MINVOL1M",
  "delay": 1,
  "hypothesis_count": 1,
  "hypotheses": [
    {
      "hypothesis_id": "H-ASI-EXAMPLE-01",
      "title": "Short economic rationale title",
      "research_family": "Predictive model signals",
      "region": "ASI",
      "universe": "MINVOL1M",
      "delay": 1,
      "decay_proposal": 4,
      "neutralization_proposal": "SUBINDUSTRY",
      "candidate_expression": "group_neutralize(add(rank(field_a), rank(field_b)), subindustry)",
      "required_fields": ["field_a", "field_b"],
      "required_operators": ["group_neutralize", "add", "rank"],
      "dataset_ids": ["model250"],
      "expected_signal_direction": "Positive: ...",
      "economic_rationale": "...",
      "research_priority": {"label": "high", "score": 90}
    }
  ]
}
```

Start from a falsifiable economic hypothesis and explain why the fields should
predict returns. Preserve the original hypothesis when refining expressions.

### Step 5 — Validate a Fast Expression (local, read-only)

```bash
PYTHONPATH=src .venv/bin/python scripts/validate_expression.py \
  --expression "group_neutralize(ts_mean(mdl250_malta_eq_score, 5), subindustry)"

# enforce Phase 2 distinct-field rule explicitly
PYTHONPATH=src .venv/bin/python scripts/validate_expression.py \
  --expression "group_neutralize(add(rank(field_a), rank(field_b)), subindustry)" \
  --field-count-rule 2_or_3

# or from a file; optional JSON/result output
PYTHONPATH=src .venv/bin/python scripts/validate_expression.py \
  --expression-file /tmp/opencode/expression.txt --json \
  --output /tmp/opencode/validation.json
```

- Exit code `0` means valid; `1` means invalid.
- Validation checks syntax, known operators/fields in the local catalogues,
  arity/named arguments, field-type advisories, distinct-field count, and
  produces a deterministic fingerprint. The input expression is never modified.
- Phase 2 candidate preparation and queueing enforce exactly 2 or 3 distinct
  fields (`duplicate references count once`); legacy expressions are reported
  as non-compliant rather than rewritten.
- Unknown fields/operators fail; field compatibility for the target
  region/universe/delay is checked again during candidate preparation and
  queueing.

### Step 6 — Prepare candidate experiments in the local ledger

```bash
# Prepare from a hypotheses file (optionally filter)
PYTHONPATH=src .venv/bin/python scripts/alpha_research.py \
  --hypotheses knowledge/hypotheses/hypotheses.json \
  --hypothesis-id H-A-b95c551d

PYTHONPATH=src .venv/bin/python scripts/alpha_research.py \
  --hypotheses knowledge/hypotheses/asi_minvol1m_hypotheses.json \
  --family predictive_model_signals --limit 5

# Inspect recorded experiments
PYTHONPATH=src .venv/bin/python scripts/alpha_research.py --list
```

- Creates/reuses ledger experiments and records `validated`/`rejected`
  candidates with fingerprints, settings, field/operator IDs, and events.
- Never submits simulations (its “Simulation submitted: False (disabled)” line is
  informational only).
- Identical fingerprints reuse existing rows without overwriting history.

### Step 7 — Queue and preview simulations (local, no network)

```bash
# Inspect policy, queue jobs, and stored results
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py inspect
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py inspect --status queued
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py --json inspect

# Validate and enqueue one experiment (no network)
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py add --experiment-id 8

# Pause/resume future live submissions (no network)
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py pause --reason "review"
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py resume

# Local tags on experiments
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py tag \
  --experiment-id 8 --tag research
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py list-tag --tag RESEARCH

# Preview queued payloads without network access or queue mutation
PYTHONPATH=src .venv/bin/python scripts/run_simulations.py --dry-run --max-submissions 1
```

Queueing requires all of the following:

1. The experiment exists and is in a validated state (`validation_status ==
   "valid"`).
2. The expression and required fields/operators validate against local
   catalogues and satisfy the strict 2/3 distinct-field rule when enabled.
3. Field compatibility evidence (not metadata-only placeholders) exists for
   the candidate's exact region/universe/delay, and regional intelligence has
   verified configuration evidence.
4. The stored simulation fingerprint matches expression + settings.
5. The candidate fingerprint is unique, no duplicate active job exists, and
   the experiment has not already been submitted.

Always review the dry-run output (`valid`, `would_submit`, `blocking_reasons`,
`payload`, and `limits`) before any live run.

### Step 8 — Submit simulations live (gated; only after review)

Live submission is explicit and conservative. Only run this after reviewing the
dry-run payload and when you intend to spend live simulations:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_simulations.py \
  --max-submissions 1 --confirm-live
```

Preconditions (all must hold):

- `config/research.yaml` has `enabled: true`, `dry_run: false`,
  `allow_automatic_submission: true`, and both `allow_alpha_submission` and
  `allow_live_trading` remain `false`.
- A valid saved BRAIN session exists (`scripts/authenticate.py`).
- The queue is not paused, and per-batch/per-run/daily/concurrency limits are
  not exceeded (global max concurrency 4 in config).
- `--confirm-live` is passed explicitly.

Behavior and guardrails:

- `POST /simulations` is attempted **at most once per job**. There are no
  automatic retries of simulation POSTs.
- It stops gracefully on per-run/daily/concurrency limits, queue pause, HTTP
  429, auth expiry, or unexpected errors. Jobs left queued remain queued.
- An ambiguous POST outcome (timeout/connection error/5xx/missing Location)
  marks the job `ambiguous`; **never automatically resubmit it** — verify on the
  platform first. Ambiguous jobs count toward active concurrency until resolved.
- It respects `max_concurrent_simulations` (4): once four simulations are
  active, the run stops with `Concurrent simulation limit reached` even if more
  jobs are queued. Per-batch and per-run caps are also enforced.
- No alpha submission or live trading occurs.

### Step 9 — Monitor simulations and ingest results

Requires live-enabled policy (`enabled: true`, `dry_run: false`,
`allow_automatic_submission: true`) and a valid session. Monitoring never
submits or resubmits.

```bash
# Poll each pending job once (safe for scripts/manual checks)
PYTHONPATH=src .venv/bin/python scripts/monitor_simulations.py --once

# Poll selected jobs once
PYTHONPATH=src .venv/bin/python scripts/monitor_simulations.py --once --job-id 2 --job-id 4

# Wait for pending jobs until terminal or timeout (up to max_wait_seconds, capped)
PYTHONPATH=src .venv/bin/python scripts/monitor_simulations.py
PYTHONPATH=src .venv/bin/python scripts/monitor_simulations.py --max-wait-seconds 120
```

Behavior:

- Polls `GET /simulations/<id>`, honors `Retry-After`, and reads
  `GET /alphas/<id>` when a simulation reaches a terminal success state.
- Terminal failures are stored as `ERROR` results with factual messages.
- Results are immutable (one per job). Metrics that are unavailable remain
  `null` and are listed in `missing_metrics`; they are never estimated or
  invented. For example, `self_correlation` and `production_correlation` often
  remain unavailable (`PENDING` on the platform).
- HTTP 429 and auth expiry stop the monitoring pass without marking jobs failed.
  Polling network errors are recorded in `last_poll_error`; rerun monitoring
  later.
- Exceeding `max_wait_seconds` raises a timeout and leaves jobs resumable for a
  later `--once` poll.

### Step 10 — Reports and evidence-based feedback (local)

```bash
# Simulation queue/results/recommendations report
PYTHONPATH=src .venv/bin/python scripts/simulation_report.py \
  --output reports/simulation_report.md

# JSON variant for tooling
PYTHONPATH=src .venv/bin/python scripts/simulation_report.py --json \
  --output /tmp/opencode/simulation_report.json

# Regenerate other local research reports (inventory, scout, hypotheses,
# expression validation, experiment summary)
PYTHONPATH=src .venv/bin/python scripts/generate_reports.py
```

`generate_reports.py` writes `dataset_inventory_report.md`,
`field_inventory_report.md`, `compatibility_report.md`,
`missing_metadata_report.md`, `field_scout_report.md` (if scout output exists),
`hypothesis_report.md` (if hypotheses exist), `expression_validation_report.md`,
`experiment_summary_report.md`, `field_rule_report.md`,
`regional_intelligence_report.md`, and `sync_status_report.md` into `reports/`.
`simulation_report.py` writes the requested path (e.g.
`reports/simulation_report.md` or `reports/simulation_report_phase2.md`).

Feedback recommendations are derived only from stored results and cite the
supporting result/experiment IDs.

---

## 6. Understanding result classifications

| Classification | Meaning |
|---|---|
| `PROMISING` | Available Sharpe/Fitness targets pass and no available target failed |
| `NEEDS_IMPROVEMENT` | At least one available research filter failed |
| `REJECTED` | Available Sharpe evidence is non-positive |
| `SIMULATED` | Simulation completed with insufficient metrics to judge |
| `ERROR` | Terminal simulation failure |

Metric keys stored when available: `sharpe`, `fitness`, `returns`, `turnover`,
`drawdown`, plus correlation fields when available (`self_correlation`,
`production_correlation`). `available_metrics` and `missing_metrics` on each
result record exactly what was observed.

The local classification is a research triage aid, not a platform submission
decision. Always inspect platform checks (e.g. `LOW_SHARPE`, `LOW_FITNESS`,
`LOW_SUB_UNIVERSE_SHARPE`, `LOW_ROBUST_UNIVERSE_SHARPE`,
`LOW_2Y_SHARPE`, `CLUSTER_TEST`) and require out-of-sample and robustness
checks before treating a candidate as high-conviction.

---

## 7. Safety and research rules

- **Phase-1/2 research dry-run discipline:** never blindly retry simulation
  POSTs; stop on auth, quota, rate-limit, or unexpected errors.
- **No alpha submission, no live trading:** `allow_alpha_submission: false` and
  `allow_live_trading: false` must remain false. Never automate alpha submission
  or production deployment; never bypass CAPTCHA/biometric/Persona checks.
- **Credentials:** never log, print, store in JSON, or commit credentials,
  cookies, authorization headers, or `.env` contents. All API calls go through
  the project's authentication/API adapter.
- **Preserve evidence:** never delete catalogue records, ledger experiments,
  events, tags, or backups (`*.bak`). Writes are atomic and ledger migrations are
  migration-safe.
- **Keep profiles separate:** CHN and ASI profiles, compatibility evidence, and
  artefacts stay distinct. Verify field type, region, universe, delay, and
  availability before use.
- **No fabricated data:** unknown fields/operators/APIs/metrics are never
  invented; missing metrics stay `None`.
- **Research quality:** start from a falsifiable economic hypothesis, preserve
  the original hypothesis when refining expressions, prefer structurally
  different ideas over cosmetic variants, and require out-of-sample and
  robustness checks; do not select solely on in-sample Sharpe.
- **Current caps:** configured caps are 5 per batch, 5 per run, 20 per day,
  and 4 concurrent simulations (configurable limits, not platform quotas).
- **Region evidence honesty:** requested regions start `unchecked` or
  `metadata_only` unless actual evidence exists; absence from caches is never
  proof of `unsupported`.
- **Unsupported:** `SUPER` simulation payloads, non-`FASTEXPR` languages, and
  unknown setting keys are rejected before any network call.

---

## 8. Troubleshooting

| Symptom / message | Cause and action |
|---|---|
| Persona URL printed, or `EOFError` during auth | Authentication ran in a non-interactive shell. Run `scripts/authenticate.py` in an interactive terminal, complete Persona in a browser, then press Enter. |
| `AuthenticationExpiredError` / HTTP 401 or 403 | Session expired or invalid. Re-run `scripts/authenticate.py`; rerun the failed command. Queued jobs/monitoring state is preserved. |
| `RateLimitError` / HTTP 429 | Stop; wait as instructed by headers/limits. Do not blind-retry submission POSTs. Ingestion reuses cached pages; queued jobs remain queued. |
| `SimulationDisabledError` | `simulation_policy.enabled` is false. Enable only deliberately if live submission is intended; otherwise use `--dry-run` and local tools. |
| `SimulationDryRunError` | `simulation_policy.dry_run` is true or `BRAIN_DRY_RUN` is set. For previews this is expected; live requires `dry_run: false` and `BRAIN_DRY_RUN` false or unset. |
| `SimulationPolicyError` | One or more policy gates are missing/invalid (e.g. `allow_automatic_submission` false, alpha/live flags true, bad limits). Fix `config/research.yaml`. |
| `LiveConfirmationRequired` | Missing `--confirm-live`. Review the dry-run payload first, then pass it only if you intend a live run. |
| Job stays `queued`, `Stopped: Concurrent simulation limit reached` | Four simulations are already active (`max_concurrent_simulations: 4`). Monitor the active jobs; submit remaining queued jobs after a slot frees. |
| `AmbiguousSubmissionError` / job status `ambiguous` | The POST outcome is unknown. **Do not resubmit.** Verify acceptance on the BRAIN platform manually; it counts toward limits until resolved. Then run `scripts/simulation_queue.py reconcile --job-id N` with `--accepted SIMULATION_ID`, `--not-accepted`, or `--abandon`. |
| `SimulationTimeoutError` / monitoring timed out | Polling exceeded `max_wait_seconds`. Job remains resumable; run `monitor_simulations.py --once` later. |
| `PollingNetworkError` | Recorded in `last_poll_error`; job preserved. Rerun monitoring later. |
| `AlphaDetailsUnavailableError` (503/`Retry-After`) | Alpha metrics are still computing. Job stays pending; poll again later. |
| `QueueRejectionError` | Experiment failed queue validation (invalid expression, wrong distinct-field count, unknown/incompatible or unverified fields, unverified configuration, unvalidated state, fingerprint mismatch). Fix the candidate or verify catalogues/compatibility, then prepare a valid candidate. |
| `DuplicateCandidateError` | The candidate fingerprint or experiment already has a job. Inspect with `simulation_queue.py inspect` and `alpha_research.py --list`; do not create cosmetic duplicates to bypass uniqueness. |
| `self_correlation` / `production_correlation` is `null` | Metric was unavailable at simulation time and recorded in `missing_metrics`; expected and not estimated. |
| Reports show old numbers | Regenerate `simulation_report.py --output reports/simulation_report.md` and/or `generate_reports.py`. |
| Commands fail to import `brain_research` | Run from repo root with `PYTHONPATH=src` and the project venv (`.venv/bin/python`). |
| Tests fail with unexpected network/env access | Tests are designed to use mocks and never read/modify `.env`; check for local modifications or missing test dependencies. |

---

## 9. Minimal daily loop

```bash
# 1. Ensure authenticated when needed
PYTHONPATH=src .venv/bin/python scripts/authenticate.py

# 2. Validate and preview locally (no network)
PYTHONPATH=src .venv/bin/python scripts/sync_platform.py --sync
PYTHONPATH=src .venv/bin/python scripts/validate_expression.py --expression "<expression>" --field-count-rule 2_or_3
PYTHONPATH=src .venv/bin/python scripts/research_catalogue.py search --region ASI --query "<topic>"
PYTHONPATH=src .venv/bin/python scripts/alpha_research.py --hypotheses <file> --limit 5
PYTHONPATH=src .venv/bin/python scripts/alpha_research.py --list
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py inspect
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py add --experiment-id <id>
PYTHONPATH=src .venv/bin/python scripts/run_simulations.py --dry-run --max-submissions 1

# 3. Only after reviewing payloads and intending a live run
PYTHONPATH=src .venv/bin/python scripts/run_simulations.py --max-submissions 1 --confirm-live

# 4. Monitor and report
PYTHONPATH=src .venv/bin/python scripts/monitor_simulations.py --once
PYTHONPATH=src .venv/bin/python scripts/simulation_report.py --output reports/simulation_report.md
```

Review the stored metrics, platform checks, and evidence-linked feedback before
deciding whether to refine, reject, or queue another structurally distinct
hypothesis.


---

## 10. Autonomous Engine & Unattended Execution (2027-01-01)

`config/research.yaml` is now configured for **unattended autonomous research**
(`enabled: true`, `dry_run: false`, `allow_automatic_submission: true`,
`require_human_approval: false`, `autonomous.enabled: true`). Alpha submission
(`allow_alpha_submission: false`) and live trading (`allow_live_trading: false`)
remain hard-disabled.

### Autonomous CLI quick reference

```bash
# Discover regions/universes/delays (cached, or add --live)
PYTHONPATH=src .venv/bin/python scripts/discover_regions.py

# Synchronize regional configs & datasets/fields (bounded, read-only)
PYTHONPATH=src .venv/bin/python scripts/sync_regions.py
PYTHONPATH=src .venv/bin/python scripts/sync_all.py

# Start / resume / inspect / gracefully stop the autonomous loop
PYTHONPATH=src .venv/bin/python scripts/run_autonomous_research.py
PYTHONPATH=src .venv/bin/python scripts/run_autonomous_research.py --resume
PYTHONPATH=src .venv/bin/python scripts/run_autonomous_research.py --stop
PYTHONPATH=src .venv/bin/python scripts/research_status.py

# Dry-run one cycle with zero network calls
PYTHONPATH=src .venv/bin/python scripts/run_autonomous_research.py --dry-run --once

# Reports
PYTHONPATH=src .venv/bin/python scripts/simulation_report.py --output reports/simulation_report.md
PYTHONPATH=src .venv/bin/python scripts/autonomous_report.py --output reports/autonomous_report.md
```

### Keeping WSL and the autonomous process alive

1. Run inside `tmux` or `screen` (e.g. `tmux new -s brain`) so closing a
   terminal does not send `SIGHUP` to the process.
2. Disable Windows sleep/hibernation while running unattended, and ensure WSL
   does not auto-shutdown idle distros (`[wsl2]` keep-alive session or an active
   `tmux` window).
3. All run state, events, feedback, and lock files persist under
   `knowledge/autonomous/` (`status.json`, `feedback.json`, `events.jsonl`,
   `run.lock`) and SQLite (`experiments/brain_research.db`). If interrupted,
   rerun `scripts/run_autonomous_research.py --resume`; orphaned `submitting`
   jobs are recovered safely as `ambiguous` and never blindly resubmitted.
4. If `state/brain.cookies` expires and non-interactive recovery fails, the
   engine stops with `state: auth_expired`. Run `scripts/authenticate.py`
   interactively, complete Persona verification in a browser, then `--resume`.
