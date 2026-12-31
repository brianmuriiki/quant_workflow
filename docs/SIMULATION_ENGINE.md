# Simulation Engine (Phase 2)

## Status

Implemented and covered by mocked tests only. **No live BRAIN simulation
submission has been made.** Configuration remains:

- `simulation_policy.enabled: false`
- `simulation_policy.dry_run: true`
- `simulation_policy.allow_automatic_submission: false`
- `simulation_policy.allow_alpha_submission: false`
- `simulation_policy.allow_live_trading: false`

Local preparation is complete: experiment `#8` is queued locally (job `1`,
status `queued`, no network call) and carries the `OP` tag. The pre-Phase-2
ledger backup is preserved at
`experiments/brain_research.db.pre_phase2.bak`.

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
| `simulation/policy.py` | Loads/validates `simulation_policy`; legacy key compatibility; research filter targets |
| `brain_api.py` | `BrainSimulationAdapter`: payload validation, `POST /simulations`, `GET /simulations/<id>`, `GET /alphas/<id>` |
| `simulation/queue.py` | Candidate re-validation, field compatibility, fingerprint uniqueness, local queue persistence, daily/concurrency/run limit accounting, pause/resume |
| `simulation/runner.py` | Dry-run preview; guarded live submission; never retries ambiguous POST; stops on limits/auth/429/unexpected errors |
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
   catalogues (unknown fields/operators never pass).
3. Field compatibility evidence exists for the candidate's
   region/universe/delay when `require_compatible_fields` is true.
4. Stored simulation fingerprint matches expression + settings.
5. Payload matches the verified `REGULAR` protocol shape.
6. Candidate fingerprint is not already queued/submitted, and the experiment
   is not already submitted (`alpha_id` or submitted simulation status).
7. Submission limits hold: per-run cap, daily cap (UTC date), concurrency cap.
8. Queue is not paused.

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
