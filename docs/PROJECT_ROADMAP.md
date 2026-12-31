# Project Roadmap

## Status by task (2026-12-31)

### Phase 1 (completed)

| Task | Description | Status |
|---|---|---|
| 1 | Repository audit + tests | Completed (`docs/PROJECT_AUDIT.md`, 63 baseline tests) |
| 2 | Inspect field ingestion | Completed |
| 3 | Incremental persistence + interruption recovery | Completed |
| 4 | Regression tests (429, partial, resume, duplicates, conflicts) | Completed |
| 5 | Full test suite | Completed (142 baseline tests before Phase 2) |
| 6 | Inspect 425-field analyst10 catalogue | Completed |
| 7 | Resume analyst10 using cache | Completed |
| 8 | Complete analyst10 in ≤5-new-page batches | Completed (6 batches, 26 new pages, 0 429) |
| 9 | Validate analyst10 catalogue | Completed (1052 unique, 43 contiguous cached pages) |
| 10 | Dataset priority + selected dataset planning | Completed (priority report); staged multi-dataset ingestion pending |
| 11 | Unified research catalogue | Completed (filters, navigation, evidence, quality) |
| 12 | Field Scout | Completed |
| 13 | Hypothesis generation | Completed (7 hypotheses; families lacking evidence skipped) |
| 14 | Operator/expression intelligence + validator CLI | Completed (103 operators, tests) |
| 15 | Alpha research preparation | Completed (7 validated ledger candidates, no submission) |
| 16 | Experiment ledger + reporting | Completed (ledger v2 migration, 8 reports) |

### Phase 2 implementation (completed, mocked-only)

| Task | Description | Status |
|---|---|---|
| 1 | Audit Phase 1 blockers + verify BRAIN simulation protocol | Completed (`docs/SIMULATION_ENGINE.md`) |
| 2 | Configurable simulation policy | Completed (`simulation/policy.py`, `config/research.yaml` stays disabled/dry-run) |
| 3 | Simulation API adapter | Completed (`brain_api.py`: payload validation, POST, poll, alpha read, explicit errors, no POST retry) |
| 4 | Queue/runner/monitor/results modules | Completed (`simulation/{queue,runner,monitor,results,policy,exceptions,feedback}.py`) |
| 5 | OP tagging consistency | Completed (`experiment_tags` canonical `OP`, legacy events preserved, experiment #8 fingerprint/expression unchanged) |
| 6 | Result collection | Completed (immutable per-job results, missing metrics recorded, no fabrication) |
| 7 | Performance classification | Completed (`SIMULATED`, `PROMISING`, `NEEDS_IMPROVEMENT`, `REJECTED`, `ERROR`) |
| 8 | Evidence-based research feedback | Completed (`simulation/feedback.py`, evidence-linked result/experiment IDs) |
| 9 | Simulation CLIs | Completed (`simulation_queue.py`, `run_simulations.py`, `monitor_simulations.py`, `simulation_report.py`) |
| 10 | Mocked regression tests | Completed (51 new Phase 2 tests; total 193 passed, no real BRAIN calls) |
| 11 | Documentation | Completed (`docs/SIMULATION_ENGINE.md`, `docs/SIMULATION_SAFETY.md`, architecture/roadmap/changelog/TODO) |

Local preparation after implementation:

- Experiment `#8` queued locally as simulation job `1` (`queued`, no network).
- `OP` tag canonicalized in `experiment_tags`; original expression/fingerprint
  and legacy `tagged` event preserved.
- Dry-run preview generated for job `1`; `reports/simulation_report.md`
  written locally.
- Pre-migration backup: `experiments/brain_research.db.pre_phase2.bak`.

## Phase 1–12 mapping

- Phase 1 audit: done.
- Phase 2 field ingestion repair: done (per-page atomic persistence, cache
  resume, states, history, tests).
- Phase 3 analyst10 completion: done (1052/1052, validated).
- Phase 4 dataset/field intelligence expansion: priority report done; staged
  ingestion of additional datasets is the next operational milestone.
- Phase 5 unified catalogue: done.
- Phase 6 Field Scout: done.
- Phase 7 hypothesis engine: done.
- Phase 8 operator/expression intelligence: done.
- Phase 9 alpha research engine: done (local preparation only).
- Phase 10 experiment ledger: done (migration-safe, events, reproducibility).
- Phase 11 research analytics: framework done (no simulation data exists at
  Phase 1 completion).
- Phase 12 reporting: done (8 reports + CLI); Phase 2 adds simulation report.

## Phase 2 live status

**Not live.** Simulation configuration remains disabled and dry-run:

- `enabled: false`, `dry_run: true`, `allow_automatic_submission: false`
- No live simulation POST has been made.
- First live simulation requires explicit user review of the proposed config
  and the exact experiment `#8` payload, then explicit user enablement and
  `--confirm-live`. See `docs/SIMULATION_SAFETY.md`.

## Next milestones (not started)

1. Human review/approval of Phase 2 live configuration and the experiment
   `#8` simulation payload before any live run.
2. After approval only: enable policy, authenticate interactively, run one
   live simulation with `--max-submissions 1 --confirm-live`, then monitor
   conservatively with `scripts/monitor_simulations.py --once`.
3. Human review of top dataset priority candidates and staged ingestion of
   one selected dataset (≤5 new pages per batch), starting with
   `china_funda_data` or `analyst69` after review.
4. Extend dataset ingestion to the same incremental/watchdog semantics as
   field ingestion (currently still end-of-loop persistence).
5. Run the unified catalogue and Field Scout after each dataset ingestion.
6. Re-generate hypotheses once multiple categories exist (enables
   cross-category family and volume/sentiment families).
7. Optional: invoke specialist agents (`hypothesis-reviewer`,
   `expression-validator`, `field-scout`) for independent review of
   candidates.
8. Do not implement alpha submission, live trading, or production deployment.
