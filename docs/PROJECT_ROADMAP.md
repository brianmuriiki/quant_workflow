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

## Phase 2 multi-region extension (completed, mocked/local)

| Task | Description | Status |
|---|---|---|
| 1 | Regional intelligence + requested-region normalization (`Twn` -> `TWN`) | Completed (`regional_intelligence.py`, `scripts/regional_intelligence.py`) |
| 2 | Evidence states (`verified`, `metadata_only`, `unchecked`, `unsupported`, `temporarily_unavailable`) | Completed; 12 requested regions reported honestly |
| 3 | Multi-region sync plan + local snapshots (`0 network calls`) | Completed (`synchronization/multi_region.py`, `sync_platform.py --sync/--regional/--plan`) |
| 4 | Full read-only sync orchestration (metadata/operators/categories + OPTIONS + evidenced datasets/fields) | Completed (gated CLI `--full-sync`; mocked test; not run live) |
| 5 | Interruption-safe dataset ingestion (per-page persistence, bounded 429 handling) | Completed |
| 6 | Strict 2-or-3 distinct-field generation/preparation/queueing | Completed (`templates.py`, `hypothesis_engine`, `alpha_research`, `queue`) |
| 7 | Global 4-concurrency + batch/day/run + verified configuration/field enforcement | Completed (`policy.py`, `queue.py`, `runner.py`) |
| 8 | `SUBMISSION_UNKNOWN` ambiguous evidence | Completed |
| 9 | Region/universe analytics + feedback + reports + field-rule/concurrency evidence | Completed |
| 10 | Mocked Phase 2 tests + documentation reconciliation | Completed (19 Phase 2 tests; 214 total passed) |

Verified local evidence remains CHN `TOP2000U` D1 and ASI
`TOP500`/`MINVOL1M`/`MINVOL10M` D1 from recorded observations. All other
requested regions are `metadata_only` or `unchecked`; live verification awaits
interactive authentication and explicit authorization.

## Phase 2 live status

**Disabled/dry-run.** Simulation configuration remains:

- `enabled: false`, `dry_run: true`, `allow_automatic_submission: false`
- No new live BRAIN API calls were made by the Phase 2 multi-region
  implementation or its mocked tests.
- The ledger preserves earlier recorded history: 13 experiments and 6
  simulation jobs/results (including 5 ASI MINVOL1M live simulations from
  prior work). Those historical records are not reset or deleted.
- First live simulation under the current policy requires explicit human
  review of config and exact payload, interactive authentication, and
  `--confirm-live`. See `docs/SIMULATION_SAFETY.md`.

## Next milestones (not started)

1. Human review/approval of Phase 2 live configuration and the next proposed
   simulation payload before any live run.
2. After approval only: enable policy, authenticate interactively (Persona if
   required), run bounded live discovery/sync if desired, then one live
   simulation with `--max-submissions 1 --confirm-live` and monitor
   conservatively with `scripts/monitor_simulations.py --once`.
3. Human review of top dataset priority candidates and staged ingestion of
   one selected dataset (≤5 new pages per batch), starting with
   `china_funda_data` or `analyst69` after review.
4. Run live authenticated region/universe discovery for the requested
   regions, then synchronize evidenced datasets/fields using bounded pages.
5. Run the unified catalogue and Field Scout after each dataset ingestion.
6. Re-generate strict 2/3-field hypotheses once multiple categories exist
   (enables cross-category family and volume/sentiment families).
7. Optional: invoke specialist agents (`hypothesis-reviewer`,
   `expression-validator`, `field-scout`) for independent review of
   candidates.
8. Do not implement alpha submission, live trading, or production deployment.
