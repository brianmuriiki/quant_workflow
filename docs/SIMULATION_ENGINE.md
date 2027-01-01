> **Autonomous Engine Status (2027-01-01):** Unattended autonomous simulation
> is **enabled** in `config/research.yaml` (`enabled: true`, `dry_run: false`,
> `allow_automatic_submission: true`, `require_human_approval: false`,
> `max_concurrent_simulations: 4`, `max_qualifying_alphas: 10`,
> `target_sharpe: 2.2`, `target_fitness: 1.0`). Historical Phase 2 notes below
> remain for protocol context. Alpha submission and live trading remain
> hard-disabled.

# Simulation Engine (Phase 2)

## Status

Implemented and covered by mocked tests; the Phase 2 multi-region work made
**no live BRAIN API calls**. Configuration remains disabled/dry-run:

- `simulation_policy.enabled: false`
- `simulation_policy.dry_run: true`
- `simulation_policy.allow_automatic_submission: false`
- `simulation_policy.allow_alpha_submission: false`
- `simulation_policy.allow_live_trading: false`
- `simulation_policy.max_concurrent_simulations: 4`
- `simulation_policy.max_submissions_per_batch: 5`
- `simulation_policy.max_submissions_per_run: 5`
- `simulation_policy.max_submissions_per_day: 20`
- `require_two_or_three_fields: true`, `require_verified_fields: true`,
  `require_compatible_configuration: true`,
  `prevent_duplicate_active_jobs: true`, `use_submission_unknown_state: true`

The ledger preserves earlier recorded history: 13 experiments and 6
simulation jobs/results (including the earlier 5 ASI MINVOL1M live
simulations and experiment `#8`). Those historical jobs are `completed` and
their results are immutable. Pre-Phase-2 and earlier backups are preserved
at `experiments/brain_research.db.pre_phase2.bak` and
`experiments/brain_research.db.pre_asi_run.bak`.

## Verified BRAIN protocol

Protocol details were verified from public WorldQuant BRAIN API
documentation/SDK mirrors (not from live simulation calls in this repository):

- `POST /simulations` with JSON:
  ```json
  {
    "type": "REGULAR",
    "settings": { "...": "..." },
    "regular": "<expression>"
  }
  ```
- Success response: `201 Created` with `Location: /simulations/<id>`.
- Polling: `GET /simulations/<id>`; while running the API may return
  `Retry-After` (float seconds) and a body with `progress` in `0..1`.
- Observed non-terminal statuses: `WAITING`, `SIMULATING`.
- Observed terminal statuses: `COMPLETE`, `WARNING`, `CANCELLED`, `TIMEOUT`,
  `ERROR`, `FAIL`.
- Terminal success responses provide an `alpha` field (an id string or an
  object containing `id`).
- Alpha metrics are read with `GET /alphas/<id>` from the `is` object
  (`sharpe`, `fitness`, `turnover`, `returns`, `drawdown`, `margin`,
  `longCount`, `shortCount`, `checks`).
- `X-Ratelimit-*` response headers and HTTP `429` responses occur; the
  adapter stops instead of retrying blindly.

The adapter is `src/brain_research/brain_api.py`
(`BrainSimulationAdapter`). It never retries a `POST`. It strips sensitive
headers and stores only sanitized response metadata.

### Payload settings

The ledger already stores `instrumentType`, `language`, `region`, `universe`,
`delay`, `decay`, and `neutralization`. For optional keys absent from a
stored experiment, the adapter fills documented protocol defaults from the
BRAIN API example and records the exact submitted payload in
`simulation_jobs.request_payload_json`:

- `truncation: 0.08`
- `pasteurization: "ON"`
- `unitHandling: "VERIFY"`
- `nanHandling: "OFF"`
- `visualization: false`

Unknown setting keys are rejected before any network call. `SUPER`
simulations and non-`FASTEXPR` languages are not supported.

## Modules

| Module | Responsibility |
|---|---|
| `simulation/exceptions.py` | Explicit exception types (disabled, dry-run, confirmation, limits, 429, auth, ambiguous submission, polling/network, malformed response, timeout) |
| `simulation/policy.py` | Loads/validates `simulation_policy` (batch/run/day/concurrency, strict 2/3 fields, verified fields/configuration, duplicate-active guards); legacy key compatibility; research filter targets |
| `brain_api.py` | `BrainSimulationAdapter`: payload validation, `POST /simulations`, `GET /simulations/<id>`, `GET /alphas/<id>` |
| `simulation/queue.py` | Candidate re-validation, distinct-field-count rule, verified field/configuration evidence, fingerprint uniqueness, duplicate active prevention, local queue persistence, batch/run/daily/concurrency limit accounting, `concurrency_evidence()`, pause/resume |
| `simulation/runner.py` | Dry-run preview; guarded live submission; enforces batch/run/daily/concurrency limits; never retries ambiguous POST; records `SUBMISSION_UNKNOWN` evidence for ambiguous outcomes; stops on limits/auth/429/unexpected errors |
| `simulation/monitor.py` | Conservative polling honoring `Retry-After`/timeouts; terminal failure handling; alpha detail fetch; result ingestion |
| `simulation/results.py` | Immutable result storage, metric extraction, missing-metric reporting, performance classification |
| `simulation/feedback.py` | Evidence-linked research feedback derived only from stored results |
| `ledger.py` | Migration-safe simulation tables, tags, state; append-only events preserved |
| `scripts/simulation_queue.py` | `inspect`, `add --experiment-id N`, `pause`, `resume`, `tag`, `list-tag` |
| `scripts/run_simulations.py` | `--dry-run`, `--max-submissions`, explicit `--confirm-live` |
| `scripts/monitor_simulations.py` | Poll submitted/running jobs, `--once`, job selection, max wait cap |
| `scripts/simulation_report.py` | Local queue/results/report generator (`reports/simulation_report.md`) |

## Queue validation

Before a candidate can enter or leave the queue, the engine verifies:

1. Experiment exists and is in a validated lifecycle state with
   `validation_status == "valid"`.
2. Expression parses and validates against the local field/operator
   catalogues (unknown fields/operators never pass). With Phase 2 policy it
   must also use exactly 2 or 3 distinct data fields; duplicate references
   count once and 1-field/4+-field expressions are rejected.
3. Field compatibility evidence exists for the candidate's exact
   region/universe/delay when `require_compatible_fields` is true, and
   placeholder/metadata-only labels are rejected when
   `require_verified_fields` is true.
4. The region/universe/delay configuration has explicit verified evidence
   in regional intelligence when `require_compatible_configuration` is true.
5. Stored simulation fingerprint matches expression + settings.
6. Payload matches the verified `REGULAR` protocol shape.
7. Candidate fingerprint is not already queued/submitted (duplicate active
   jobs are rejected), and the experiment is not already submitted (`alpha_id`
   or submitted simulation status).
8. Submission limits hold: per-batch cap, per-run cap, daily cap (UTC date),
   and global concurrency cap (default 4). Active statuses are `submitting`,
   `submitted`, `running`, `ambiguous`.
9. Queue is not paused.

Two candidate classes are never auto-submitted: `ambiguous` jobs require
human verification against the platform; `failed`/`completed` jobs are not
requeued automatically.

## Monitoring and classification

- Polling sleeps by `Retry-After` when present, otherwise
  `polling_interval_seconds`, bounded by `max_wait_seconds`; exceeding the
  wait raises `SimulationTimeoutError`.
- HTTP `429` and authentication expiry stop monitoring with explicit
  exceptions and do not mark the simulation failed.
- Polling network errors are recorded in `last_poll_error`, stop that pass,
  and leave the job resumable; polling is safe to retry later.
- Terminal success fetches alpha details and stores one immutable result per
  job. `GET /alphas/<id>` unavailability (`503`/`Retry-After`) keeps the job
  pending.
- Terminal failure (`CANCELLED`, `TIMEOUT`, `ERROR`, `FAIL`, or missing alpha)
  stores a result with classification `ERROR` and the factual error message.
- Missing metrics remain `None` and are listed in `missing_metrics`; they are
  never estimated or invented.

Classification labels:

| Label | Meaning (relative to configured aspirational research filters) |
|---|---|
| `PROMISING` | Available Sharpe/Fitness targets pass and no available target failed |
| `NEEDS_IMPROVEMENT` | At least one available target failed |
| `REJECTED` | Sharpe evidence is non-positive |
| `SIMULATED` | Simulation completed but insufficient metrics to judge |
| `ERROR` | Terminal simulation failure |

Targets come from `config/research.yaml` `targets` and are research filters,
not universal platform submission rules.

## Phase 2 multi-region concurrency and evidence additions

- `max_concurrent_simulations: 4` in config is the global cap counted from
  SQLite active jobs; `check_submission_limits` rejects the 5th concurrent
  submission even across multiple runs.
- `max_submissions_per_batch` is enforced alongside per-run and UTC-day caps;
  `--max-submissions` can only lower the effective run/batch cap.
- `queue.concurrency_evidence()` reports configured caps, active jobs,
  remaining capacity, and limit status for local evidence reports.
- Ambiguous POST outcomes keep DB status `ambiguous` and add
  `submission_state: SUBMISSION_UNKNOWN` to the
  `simulation_submission_ambiguous` event; jobs remain non-resubmittable.
- Reports include regional intelligence, sync status, field-rule compliance,
  and concurrency evidence (`scripts/simulation_report.py`,
  `scripts/generate_reports.py`).

## Ledger additions

Migration-safe additions in `src/brain_research/ledger.py`:

- `experiment_tags` (canonical uppercase tags; legacy `tagged` events
  backfilled without deleting events; experiment `#8` tag `op` → `OP` while
  expression/fingerprint/events remain unchanged)
- `simulation_jobs` (queued/submitting/submitted/running/completed/failed/
  ambiguous, unique candidate fingerprint, payload, safe metadata, errors,
  poll tracking)
- `simulation_results` (one immutable result per job, metrics, availability,
  correlations, raw responses, timestamps)
- `simulation_state` (queue pause state/reason)

## Mocked test coverage

`tests/test_simulation_policy_adapter.py`,
`tests/test_simulation_queue_runner.py`, and
`tests/test_simulation_monitor.py` cover:

- disabled policy and dry-run gating, confirmation requirement
- invalid expressions, unknown fields, incompatible fields
- duplicate fingerprints and duplicate in-flight candidates
- per-run, daily, and concurrency limits
- successful mocked submission, async polling, `Retry-After`
- HTTP `429`, authentication expiry, polling network timeout
- ambiguous submission result (never retried)
- terminal simulation failure
- result collection, missing-metric non-fabrication, duplicate result
  prevention
- classification and evidence-linked feedback
- ledger persistence and OP tag preservation

All tests use fake sessions/adapters; no test calls the BRAIN network.
