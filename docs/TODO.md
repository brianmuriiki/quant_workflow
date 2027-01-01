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
- [x] Phase 2 multi-region: requested region normalization + evidence-labelled regional intelligence
- [x] Phase 2 multi-region: local sync snapshots (0 network), sync plan, gated full read-only sync orchestration
- [x] Phase 2 multi-region: interruption-safe per-page dataset ingestion
- [x] Phase 2 multi-region: strict 2/3 distinct-field templates, generation, preparation and queue enforcement
- [x] Phase 2 multi-region: global 4-concurrency enforcement, batch/run/day limits, verified field/config checks, `SUBMISSION_UNKNOWN`
- [x] Phase 2 multi-region: region/universe analytics/feedback/reporting + field-rule and concurrency reports
- [x] Phase 2 multi-region: 19 mocked tests (214 total passed) + docs reconciled; no live BRAIN calls

## Pending

- [ ] **User review of proposed live simulation configuration and exact experiment #8 payload** (required before live)
- [ ] After explicit approval only: enable simulation policy, authenticate interactively, submit first live simulation with `--max-submissions 1 --confirm-live`
- [ ] After approval only: monitor job conservatively (`monitor_simulations.py --once`) and review collected results
- [ ] Human review of dataset priority ranking before staged ingestion
- [ ] Staged field ingestion for next selected dataset(s) in ≤5-new-page batches
- [ ] Authenticated live region/universe verification for the 10 metadata-only/unchecked requested regions
- [ ] Rebuild unified catalogue/Field Scout/hypotheses after each dataset expansion
- [ ] Add volume/liquidity, sentiment and cross-category hypotheses once fields exist
- [ ] Optional specialist-agent review of hypotheses and expressions
- [ ] Explicitly out of scope: alpha submission, live trading, production deployment

## Current live-safety state

Simulation remains **disabled/dry-run** (`enabled: false`, `dry_run: true`,
`allow_automatic_submission: false`). The Phase 2 multi-region implementation
and tests made no live BRAIN calls. The ledger preserves earlier recorded
history (13 experiments, 6 completed simulation results including the prior 5
ASI MINVOL1M live simulations). No alpha submission or live trading has been
implemented.
