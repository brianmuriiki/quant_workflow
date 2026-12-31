# TODO List

## Completed (verified)

- [x] Repository audit and baseline test run (63 passed)
- [x] Field ingestion incremental persistence + states + resume + tests
- [x] Atomic field catalogue writes
- [x] Complete analyst10 CHN TOP2000U D1 ingestion (1052 unique fields)
- [x] Validate analyst10 counts, IDs, compatibility, pagination cache evidence
- [x] Dataset priority report (75 datasets)
- [x] Unified research catalogue build/validate/search/navigate/evidence
- [x] Field Scout module, CLI, results artefact, tests
- [x] Hypothesis engine (families A–J; 7 hypotheses generated)
- [x] Operator index (103 operators), expression validator, templates, CLI, tests
- [x] Alpha research preparation + ledger storage (7 validated candidates)
- [x] Ledger schema migration + append-only events + reproducible fingerprints
- [x] Analytics metrics framework (no fabricated results)
- [x] Reporting module + 8 generated reports
- [x] Documentation suite
- [x] Phase 2: verify BRAIN simulation protocol and record audit
- [x] Phase 2: configurable disabled/dry-run simulation policy with legacy key compatibility
- [x] Phase 2: guarded BRAIN simulation adapter (payload validation, no POST retry, 429/auth/ambiguous exceptions)
- [x] Phase 2: local simulation queue with candidate validation, compatibility, fingerprint uniqueness, limits, pause/resume
- [x] Phase 2: guarded runner (dry-run preview, live policy+confirmation gates, no automatic resubmit)
- [x] Phase 2: conservative monitor with Retry-After/max-wait, 429/auth/network handling, result ingestion
- [x] Phase 2: immutable results, missing-metric honesty, classification, evidence-linked feedback
- [x] Phase 2: migration-safe simulation ledger tables + OP tag preservation (backup `brain_research.db.pre_phase2.bak`)
- [x] Phase 2: CLIs `simulation_queue.py`, `run_simulations.py`, `monitor_simulations.py`, `simulation_report.py`
- [x] Phase 2: 51 mocked tests, total 193 passed; no live BRAIN calls
- [x] Phase 2: documentation `SIMULATION_ENGINE.md`, `SIMULATION_SAFETY.md`, architecture/roadmap/changelog/TODO
- [x] Phase 2 local preparation: experiment #8 queued (job 1, queued), OP tag, dry-run preview, report

## Pending

- [ ] **User review of proposed live simulation configuration and exact experiment #8 payload** (required before live)
- [ ] After explicit approval only: enable simulation policy, authenticate interactively, submit first live simulation with `--max-submissions 1 --confirm-live`
- [ ] After approval only: monitor job conservatively (`monitor_simulations.py --once`) and review collected results
- [ ] Human review of dataset priority ranking before staged ingestion
- [ ] Staged field ingestion for next selected dataset(s) in ≤5-new-page batches
- [ ] Apply interruption-safe per-page persistence pattern to dataset ingestion
- [ ] Rebuild unified catalogue/Field Scout/hypotheses after each dataset expansion
- [ ] Add volume/liquidity, sentiment and cross-category hypotheses once fields exist
- [ ] Optional specialist-agent review of hypotheses and expressions
- [ ] Explicitly out of scope: alpha submission, live trading, production deployment

## Current live-safety state

Simulation remains **disabled** (`enabled: false`, `dry_run: true`,
`allow_automatic_submission: false`). No live simulation, alpha submission, or
live trading has been executed.
