# Project Audit — Phase 1 (2026-12-31)

> **Phase 2 status note (2027-01-01):** This document is the historical Phase 1
audit snapshot. Most limitations listed below were subsequently resolved in the
Phase 2 multi-region extension: field and dataset ingestion both persist
per-page atomically with cache reuse/status/resume, and `agents`/`synchronization`
were extended with regional intelligence, strict 2/3-field generation, global
4-concurrency enforcement, analytics/feedback/reporting, and mocked tests. See
`docs/CHANGELOG.md` and `README.md` for current state.

Scope: audit of `~/quantWorkflow/brain-research-phase1` before any code changes.
Evidence: full file listing, module inspection, SQLite schema inspection, catalogue
inspection, git status, and `PYTHONPATH=src python -m pytest tests/ -v` (63 passed).

## 1. Existing architecture

```
config/research.yaml          CHN/ASI profiles, simulation policy (disabled, dry-run)
src/brain_research/
  authentication.py           Persona-capable session auth, cookie reuse (state/brain.cookies)
  brain_api.py                Phase-1 dry-run API boundary (no network calls)
  config.py                   YAML config loader / profile lookup
  metadata.py                 Cached /operators and /data-categories discovery
  fingerprint.py              Deterministic expression+settings SHA-256 fingerprint
  ledger.py                   SQLite experiments table (single table, 0 rows today)
  synchronization/            Platform capability/compatibility snapshots
  dataset_intelligence/       Dataset normalization, merge, search, validation, categories
  field_intelligence/         Field normalization, merge, search, validation
  ingestion/
    datasets.py               Read-only cached /data-sets ingestion (batch-based)
    fields.py                 Read-only cached /data-fields ingestion
  relationship_intelligence/  Dataset-field joins, orphan detection
  research_catalogue/         Unified catalogue build/validate/search/inspect
scripts/                      CLI entry points for each subsystem (incl. research_catalogue.py)
knowledge/                    Cached API payloads, catalogues (datasets 75, fields 425, categories 62)
experiments/brain_research.db SQLite ledger
tests/                        7 test files, 63 tests, all passing
```

Observed data:
- Dataset catalogue: 75 CHN TOP2000U D1 datasets, schema_version 2, compatibility observations.
- Field catalogue: 425 unique fields, all `analyst10`, `CHN TOP2000U D1`, all `source_record`s present,
  5 `ingestion_history` entries, backup `field_catalogue.json.pre_recovery.bak` preserved.
- Raw field pages: offsets 0..400 in steps of 25 (17 pages), all `count=1052`, 25 records each,
  unique IDs = 425, exact match with catalogue.
- Raw dataset pages: offsets 0, 25, 50 (75 datasets).
- Category catalogue: 17 parents / 45 children; operators cache: 103; categories cache: 17.

## 2. Completed components

- Authentication with saved-session validation/reuse (no credential logging).
- Config profiles and dry-run simulation policy (`simulation.enabled: false`).
- Metadata cache loader (`operators.json`, `data_categories.json`).
- Dataset intelligence (normalize/merge/search/validate) and conservative cached dataset ingestion.
- Field intelligence (normalize/merge/search/validate; compatibility never inherited from dataset).
- Relationship catalogue (orphan detection, dataset summaries).
- Unified research catalogue (build/validate/inspect/search CLI).
- Category intelligence.
- SQLite ledger bootstrap (schema exists, no rows).
- Test suite covering core, intelligence, ingestion, relationships, catalogue.

## 3. Incomplete components

- Interruption-safe field ingestion (Phase 2): currently accumulates all pages in memory and only
  merges/saves at the end of the loop. HTTP 429 or any exception discards already-fetched pages from
  the catalogue (raw cache survives). No ingestion status states, no resume from cached pages,
  no per-run vs catalogue-total separation.
- Field ingestion resume: loop always starts at `offset = page_number * limit` and charges cached
  pages against `max_pages`, so it cannot efficiently continue after interruption.
- Phase 4–12 subsystems: dataset priority, Field Scout, hypothesis engine, expression intelligence,
  alpha research preparation, experiment ledger improvements, analytics, reporting.
- Documentation: `docs/` did not exist before this audit.

## 4. Bugs / defects found

1. **Field ingestion non-incremental persistence** (`ingestion/fields.py`): merge + save only after
   the loop. A 429/network failure loses the run's records from the catalogue despite raw cache.
2. **Resume semantics broken**: cached pages consume the `max_pages` budget and start at offset 0;
   no skip-to-next-missing logic.
3. **No ingestion status tracking**: `configuration_complete` only; no `in_progress/rate_limited/
   failed/partial/completed` states, no failure detail, no per-run API/cache accounting.
4. **`save_catalogue` for fields is non-atomic** (`field_intelligence/fields.py`): direct write can
   truncate the catalogue on interruption; dataset/raw saves already use tmp+replace.
5. **Catalogue-derived completeness**: `collected` counts only current-run records, so a resumed run
   touching the last 2 records computes `complete = 2 >= 1052 = False` even when the catalogue is
   complete. Completeness must use pagination evidence.
6. **Changing totals across runs not recorded**; only within-run changes raised an error.
7. **No duplicate-record handling within a page**: `build_catalogue` raises on duplicate IDs in one
   page rather than deduplicating/detecting in the ingestion layer.
8. **Ingestion history**: no run IDs/timestamps per update, no separation of new fields added vs
   records processed vs catalogue total.
9. Minor: dataset ingestion shares same end-of-loop pattern (left unchanged for now; field ingestion
   is the priority; should be revisited with the same pattern later).

## 5. Duplicate functionality

- `save_raw_response` / `load_raw_response` / `validate_payload` / `configuration_key` are duplicated
  between `ingestion/datasets.py` and `ingestion/fields.py`. Acceptable for now; could be extracted
  later without behavior change.
- `search_fields` / `search_datasets` / `search_relationships` share filter patterns; keep separate.

## 6. Missing tests

- Field ingestion: 429 after successful pages, network exception after successful pages, malformed
  response, cache reuse on resume, resume after interruption, duplicate records, duplicate pages,
  metadata conflict, changed reported total (within and across runs), empty response, incomplete
  final page, complete multi-page ingestion, existing-catalogue merge, accurate history.
- End-to-end CLI/script tests, auth tests (no network), ledger tests.

## 7. Data integrity risks

- Non-atomic field catalogue save could corrupt the catalogue on crash (fix: atomic replace).
- Partial ingestion previously unrecorded in catalogue (raw cache only).
- Completeness must be derived from pagination evidence (offsets + payload count + unique IDs),
  not merely catalogue row count.
- Field metadata conflicts are recorded in `metadata_conflicts`; verify they survive per-page merge.
- `source_records` preservation must hold through repeated cached-page replay (idempotency).
- Backup file `knowledge/fields/field_catalogue.json.pre_recovery.bak` must never be modified.

## 8. API safety risks

- No retry loops exist in field ingestion; 429 raises `FieldRateLimitError` immediately (good).
- `max_pages` default 1; controlled batches limited to 5 new pages per AGENTS rules.
- Cached pages must not invoke the API; `fetch_field_page` checks cache first but ingest loop must
  not request cached offsets at all.
- Authentication reuses saved cookies; no credential output observed.
- Simulation submission is disabled (config + BrainApiClient raises).

## 9. Recommended implementation order

1. Fix incremental, interruption-safe field ingestion with per-page merge + atomic save + ingestion
   states + resume over cache; add regression tests (Phase 2).
2. Run full suite; inspect existing 425-field catalogue (Phase 3 pre-check).
3. Resume analyst10 in ≤5-new-page batches from raw cache, verify 1052 unique fields and pagination
   evidence; stop immediately on 429.
4. Then Phase 4 dataset priority → Phase 5 unified catalogue enrichment → Phase 6 Field Scout →
   Phase 7 hypotheses → Phase 8 expression intelligence → Phase 9 alpha prep → Phase 10–12.
