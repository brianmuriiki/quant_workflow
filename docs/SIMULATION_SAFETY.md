# Simulation Safety Policy (Phase 2)

## Current state

- Simulation mode is **disabled** in `config/research.yaml`:
  `enabled: false`, `dry_run: true`,
  `allow_automatic_submission: false`.
- No live BRAIN simulation submission, alpha submission, or trading
  deployment has been performed.
- Phase 2 implementation was validated with mocked tests only.
- Local preparation only: experiment `#8` is queued as job `1` with status
  `queued`; no network request was made by queueing.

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

## Required gates before any live simulation

All of the following must be true; the config must be changed explicitly by
the user (never silently by code):

```yaml
simulation_policy:
  enabled: true
  dry_run: false
  max_submissions_per_run: 3
  max_submissions_per_day: 20
  max_concurrent_simulations: 1
  require_validated_expression: true
  require_compatible_fields: true
  require_unique_fingerprint: true
  allow_automatic_submission: true
  allow_alpha_submission: false
  allow_live_trading: false
  polling_interval_seconds: 10
  max_wait_seconds: 600
```

The submission CLI additionally requires:

1. A valid saved BRAIN session (`scripts/authenticate.py` run explicitly).
2. A candidate that re-validates against local catalogues and compatibility
   evidence, is not already submitted, and is not a duplicate fingerprint.
3. Limits not exceeded (per run, UTC day, concurrency; `--max-submissions`
   can only lower the policy cap).
4. Queue not paused.
5. Explicit `--confirm-live` after the user reviews the dry-run payload.

No live submission should occur until the user approves this configuration
and the first proposed payload in writing.

## Error handling rules

| Situation | Engine behavior |
|---|---|
| Policy disabled / dry-run / missing auto flag | Refuse before network; explicit exception |
| Missing `--confirm-live` | Refuse before network (`LiveConfirmationRequired`) |
| Invalid/unknown/incompatible expression | Reject at queue and re-check before submit |
| Duplicate candidate fingerprint | Reject at queue; no overwrite |
| Per-run/daily/concurrency limit | Refuse or stop gracefully; no POST |
| Queue paused | No POST; jobs stay queued |
| `POST` timeout/connection error/5xx/missing Location | `AmbiguousSubmissionError`; job marked `ambiguous`; **never resubmitted**; human must verify acceptance on platform |
| `POST` HTTP `429` | `RateLimitError`; job stays queued, no `submitted_at`, stop run |
| `POST` HTTP `401/403` | `AuthenticationExpiredError`; job stays queued, stop run |
| `POST` explicit `400/422` rejection | `SubmissionRejectedError`; job `failed`, no auto retry |
| Poll HTTP `429` | `RateLimitError`; job preserved, stop monitoring pass |
| Poll auth expiry | `AuthenticationExpiredError`; job preserved, stop monitoring pass |
| Poll network error | `PollingNetworkError`; recorded in `last_poll_error`, job preserved/resumable |
| Poll malformed response | `MalformedResponseError`; job preserved, stop |
| Poll wait exceeds `max_wait_seconds` | `SimulationTimeoutError`; job left for later inspection |
| Alpha details still computing (`503` + `Retry-After`) | Stay pending; retry polling later |
| Terminal simulation failure | Result stored as `ERROR` with factual message; no fabricated metrics |

## Data and credential handling

- All API access goes through `BrainSimulationAdapter`/existing authentication
  helpers; no direct `requests` calls in simulation modules.
- Response metadata keeps only allow-listed headers (`location`, `retry-after`,
  `content-type`, `x-ratelimit-*`, `date`) and sanitized body previews.
- Stored request metadata contains method/path/timing only—not cookies or
  credentials.
- Ambiguous submissions are intentionally left `ambiguous` and counted toward
  active concurrency/daily safeguard accounting until a human resolves them.

## Operator controls

Pause/resume local submission queue (no network):

```bash
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py pause --reason "review"
PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py resume
```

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

- `experiments/brain_research.db.pre_phase2.bak` (created before Phase 2
  ledger migration)
- `experiments/brain_research.db.pre_phase9.bak`
- `knowledge/fields/field_catalogue.json.pre_recovery.bak`
- `knowledge/fields/field_catalogue.json.pre_phase3_batch1.bak`

Backups are never overwritten or deleted. Experiment `#8` retains its
original expression, fingerprints, and historical events; its OP tag is
represented canonically in `experiment_tags` while legacy events remain
intact.
