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

- [x] Autonomous engine: config enabled, orchestrator bugfix, hot-reload after sync, feedback `by_family`, CLI shortcuts
- [x] Replay cached `ASI_MINVOL1M_D1` raw datasets/fields (75 → 181 datasets, 1,058 → 1,769 fields, 0 network calls)
- [x] Preserve cached `OPTIONS /simulations` evidence during local sync (`cached_authenticated_options_schema`)
- [x] Autonomous mocked test suite (`tests/test_autonomous_engine.py`); full suite **223 passed**
- [x] Update README, howtouse (incl. WSL keep-alive), and CHANGELOG
- [x] Hypothesis-driven optimization package (`hypothesis_optimization/`, 12 modules) + 7 reports (`scripts/hypothesis_report.py`)
- [x] Enforce global `max_operators: 8` & `[2, 3]` distinct-field AST limits across validator, templates, generator, queue, repair, cross-region & RAA
- [x] Tighten `submission_readiness.py` so pending checks never pass `BRAIN_CHECKS_PASSED`
- [x] Mocked tests in `tests/test_hypothesis_optimization.py`

## Pending

- [ ] Poll running job #8 (`experiment #15`, `ASI/MINVOL1M/D1`, sim `1FwYNg1R64TO90VGrPlKQAQ`) via `monitor_simulations.py --once` or autonomous loop (never resubmit)
- [ ] Run `scripts/run_autonomous_research.py` continuously in live mode until `qualifying_alphas_found == 10`
- [ ] Synchronize additional verified regions/datasets/fields (`USA`, `GLB`, `GBR`, `EUR`, `AMR`, `HKG`, `DEU`, `IND`, `ALL`, `KOR`) in bounded batches
- [ ] Explicitly out of scope: alpha submission, live trading, production deployment

## Current live-safety state

Unattended autonomous research is **enabled** in `config/research.yaml`
(`enabled: true`, `dry_run: false`, `allow_automatic_submission: true`,
`require_human_approval: false`, `autonomous.enabled: true`). Alpha submission
and live trading remain hard-disabled (`false`). Current ledger: **15**
experiments, **8** simulation jobs (7 completed, 1 running), **7** stored
results, **`0 / 10`** qualifying alphas confirmed.
