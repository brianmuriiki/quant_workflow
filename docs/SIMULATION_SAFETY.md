> **Autonomous Engine Status (2027-01-01):** The user explicitly authorized
> unattended autonomous BRAIN simulation submissions for research
> (`enabled: true`, `dry_run: false`, `allow_automatic_submission: true`,
> `require_human_approval: false`). All hard prohibitions below remain
> enforced: `allow_alpha_submission: false`, `allow_live_trading: false`,
> global concurrency cap `4`, strict 2/3 distinct fields, no blind POST
> retries, `SUBMISSION_UNKNOWN` blocks further submits, and interactive Persona
> auth is never bypassed.

# Simulation Safety Policy (Phase 2)

## Current state

- Simulation mode is **disabled and dry-run** in `config/research.yaml`:
  `enabled: false`, `dry_run: true`, `allow_automatic_submission: false`.
- The Phase 2 multi-region implementation and its mocked tests made **no live
  BRAIN API calls**.
- The SQLite ledger preserves earlier recorded history: 13 experiments and 6
  simulation jobs/results (including the earlier 5 ASI MINVOL1M live
  simulations and experiment #8). Those rows are historical evidence and are
  never reset or deleted.
- Simulation remains disabled until a human explicitly reviews config and the
  first proposed payload.

## Hard prohibitions

These remain disabled and are not implemented:

- Alpha submission (`allow_alpha_submission: false`)
- Live trading / production deployment (`allow_live_trading: false`)
- `SUPER` simulation payloads
- Automatic resubmission after any ambiguous POST/network failure
- Automatic retries of `POST /simulations`
- Bypassing CAPTCHA/biometric/Persona checks (`scripts/authenticate.py`
  handles interactive verification explicitly)
- Logging, storing, or printing credentials, cookies, or authorization
  headers
- Reading or modifying `.env` during tests
- Deleting catalogue records, experiment rows, events, tags, or backups

## Strict Phase 2 rules

- Expressions generated, prepared, or queued under Phase 2 policy must use
  **exactly 2 or 3 distinct data fields**. Duplicate references to the same
  field count once. One-field and four-or-more-field expressions are rejected.
- A simulation configuration (region/universe/delay) must have explicit
  verified evidence in regional intelligence when
  `require_compatible_configuration: true`.
- Fields must have non-placeholder compatibility evidence for the exact
  configuration when `require_verified_fields: true`.
- Maximum global concurrent simulations is **4**
  (`max_concurrent_simulations: 4`), counted from active jobs
  (`submitting`, `submitted`, `running`, `ambiguous`).
- Per-batch (`max_submissions_per_batch`), per-run
  (`max_submissions_per_run`), and per-day (`max_submissions_per_day`) limits
  are enforced locally. Config defaults are 5 / 5 / 20.
- Duplicate active candidates are prevented. Ambiguous submissions remain DB
  status `ambiguous` and emit `SUBMISSION_UNKNOWN` evidence; they count toward
  concurrency until resolved and are never auto-resubmitted.

## Required gates before any live simulation

All of the following must be true; the config must be changed explicitly by
the user (never silently by code):

```yaml
simulation_policy:
  enabled: true
  dry_run: false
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
  allow_automatic_submission: true
  allow_alpha_submission: false
  allow_live_trading: false
  polling_interval_seconds: 10
  max_wait_seconds: 600
```

The submission CLI additionally requires:

1. A valid saved BRAIN session (`scripts/authenticate.py` run explicitly).
2. A candidate that re-validates against local catalogues, strict 2/3-field
   rule, verified field compatibility, and verified regional configuration
   evidence; it must not already be submitted or duplicate an active
   fingerprint.
3. Limits not exceeded (per batch, per run, UTC day, concurrency;
   `--max-submissions` can only lower the policy cap).
4. Queue not paused.
5. Explicit `--confirm-live` after the user reviews the dry-run payload.

No new live submission should occur until the user approves this configuration
and the first proposed payload in writing.

## Error handling rules

| Situation | Engine behavior |
|---|---|
| Policy disabled / dry-run / missing auto flag | Refuse before network; explicit exception |
| Missing `--confirm-live` | Refuse before network (`LiveConfirmationRequired`) |
| Invalid/unknown/incompatible expression or wrong distinct-field count | Reject at queue and re-check before submit |
| Unverified region/universe/delay configuration | Reject when `require_compatible_configuration` is true |
| Duplicate candidate fingerprint / duplicate active job | Reject at queue; no overwrite |
| Per-batch/per-run/daily/concurrency limit | Refuse or stop gracefully; no POST |
| Queue paused | No POST; jobs stay queued |
| `POST` timeout/connection error/5xx/missing Location | `AmbiguousSubmissionError`; job marked `ambiguous` with `SUBMISSION_UNKNOWN` evidence; **never resubmitted**; human must verify acceptance on platform |
| `POST` HTTP `429` | `RateLimitError`; job stays queued, no `submitted_at`, stop run |
| `POST` HTTP `401/403` | `AuthenticationExpiredError`; job stays queued, stop run |
| `POST` explicit `400/422` rejection | `SubmissionRejectedError`; job `failed`, no auto retry |
| Poll HTTP `429` | `RateLimitError`; job preserved, stop monitoring pass |
| Poll auth expiry | `AuthenticationExpiredError`; job preserved, stop monitoring pass |
| Poll network error | `PollingNetworkError`; recorded in `last_poll_error`, job preserved/resumable |
| Poll malformed response | `MalformedResponseError`; job preserved, stop |
| Poll wait exceeds `max_wait_seconds` | `SimulationTimeoutError`; job left for later inspection |
| No final state after `autonomous.max_job_runtime_seconds` | Autonomous loop marks the job `failed` / `stalled` and frees its slot, only after BRAIN answers a poll past the deadline; no result stored, no resubmission |
| Daily limit reached with work in flight | No new submissions; running simulations and requested checks are collected, then the loop stops |
| Second instance started | Exits with `lock_held`; the running instance's status and stop request are untouched |
| Submission check still computing | Asked again after `Retry-After`; marked `failed` after an hour |
| Submission check network/malformed error | Retried up to 3 times 30 s apart, then `failed`; `429`/`401`/`403` stop the loop |
| Catalogue sync HTTP `429` / `401` / `403` | Loop stops before submitting |
| Alpha details still computing (`503` + `Retry-After`) | Stay pending; retry polling later |
| Terminal simulation failure | Result stored as `ERROR` with factual message; no fabricated metrics |

## Data and credential handling

- All API access goes through `BrainSimulationAdapter` or existing
  authentication/metadata helpers; simulation modules do not make direct
  network calls outside the adapters.
- Regional discovery uses read-only `OPTIONS /simulations`; full sync uses
  read-only metadata and catalogue endpoints. HTTP 429/5xx backoff is bounded
  and auth errors are not retried. Ingestion persists each completed page
  atomically and stops on the first error.
- Response metadata keeps only allow-listed headers (`location`, `retry-after`,
  `content-type`, `x-ratelimit-*`, `date`) and sanitized body previews.
- Stored request metadata contains method/path/timing only—not cookies or
  credentials.
- Ambiguous submissions are intentionally left `ambiguous`, emit
  `SUBMISSION_UNKNOWN` evidence, and count toward active concurrency/daily
  safeguard accounting until a human resolves them.

## Operator controls

Pause/resume local submission queue (no network):

```bash
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py pause --reason "review"
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py resume
```

Resolve an `ambiguous` or `stalled` job (no network). Check the simulation on
the BRAIN website first, then choose one:

```bash
# BRAIN has the simulation: resume polling it
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py reconcile --job-id 12 --accepted SIMULATION_ID
# BRAIN never received it: requeue it (the next live run WILL submit it)
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py reconcile --job-id 12 --not-accepted
# Cannot tell, or no longer wanted: give up without resubmitting
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py reconcile --job-id 12 --abandon
```

Ask again for an alpha's submission checks after they were marked `failed`:

```bash
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py recheck --alpha-id ALPHA_ID
```

Checks are requested with `GET /alphas/<id>/check`, which evaluates an alpha
without submitting it. Alpha submission stays unimplemented.

A `stalled` job was accepted by BRAIN, so only `--accepted` with its own
simulation ID applies.

Previews and reports (no network):

```bash
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py inspect
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py add --experiment-id 8
PYTHONPATH=src .venv/bin/python scripts/run_simulations.py --dry-run --max-submissions 1
PYTHONPATH=src .venv/bin/python scripts/simulation_report.py
```

Future live commands (do not run without explicit user approval):

```bash
PYTHONPATH=src .venv/bin/python scripts/run_simulations.py --max-submissions 1 --confirm-live
PYTHONPATH=src .venv/bin/python scripts/monitor_simulations.py --once
PYTHONPATH=src .venv/bin/python scripts/monitor_simulations.py
```

## Backups and preservation

All existing backups remain untouched:

- `experiments/brain_research.db.pre_phase2.bak`
- `experiments/brain_research.db.pre_asi_run.bak`
- `experiments/brain_research.db.pre_phase9.bak`
- `config/research.yaml.pre_asi_run.bak`
- `config/research.yaml.pre_phase2_live.bak`
- `knowledge/fields/field_catalogue.json.pre_recovery.bak`
- `knowledge/fields/field_catalogue.json.pre_phase3_batch1.bak`
- `knowledge/fields/field_catalogue.json.pre_asi_candidates.bak`

Backups are never overwritten or deleted. Existing experiments, events, tags,
jobs, and results are preserved; Phase 2 adds evidence around them without
rewriting historical expressions.
