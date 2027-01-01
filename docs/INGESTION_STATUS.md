# Ingestion Status

Last updated: 2027-01-01 (UTC)

## Phase 2 multi-region ingestion and sync status

- Requested regions: CHN, ASI, USA, GLB, GBR, EUR, TWN, AMR, HKG, DEU, IND,
  ALL (canonical uppercase; `Twn` -> `TWN`).
- Live read-only `OPTIONS /simulations` discovery (2027-01-01, 1 network
  request) verified 11 of 12 requested regions, including CHN (TOP2000U,
  delays 0/1) and ASI (TOP500 / MINVOL1M / MINVOL10M D1). TWN was absent from
  the options schema and is marked `unsupported`; KOR was observed as an
  additional supported region. See
  `knowledge/platform/regional_intelligence.json` and
  `reports/regional_intelligence_report.md`.
- Local sync (`scripts/sync_platform.py --sync`): 0 network requests;
  category count 17, operator count 103, dataset count 75, field count 1058.
- Dataset ingestion now persists each page atomically, reuses cached pages,
  and preserves completed pages when a later page hits HTTP 429.
- `scripts/sync_platform.py --plan` lists 4 evidenced targets:
  ASI MINVOL10M D1, ASI MINVOL1M D1, ASI TOP500 D1, CHN TOP2000U D1.
- Live OPTIONS discovery was executed once with interactive authentication;
  no live dataset, field, or metadata ingestion sync was executed. Full
  read-only orchestration remains gated behind interactive authentication
  (`--discover-live` / `--full-sync`) and requires explicit approval.

## Dataset catalogue — CHN / TOP2000U / D1

- Datasets catalogued: **75** (raw cache: offsets 0, 25, 50).
- Source: `knowledge/fields/dataset_catalogue.json`.
- Compatibility evidence: dataset-level `observed_response` observations.
- Research priority report generated:
  `knowledge/research_catalogue/dataset_priority.json` (75 datasets scored).
- Top ranked datasets (priority is metadata/research relevance, NOT alpha
  performance): `analyst10`, `china_funda_data`, `fundamental27`,
  `analyst69`, `fundamental23`, `other370`, `analyst45`, `fundamental5`,
  `model175`, `model14`.
- Staged multi-dataset field ingestion is **not started**; only `analyst10`
  has fields ingested. Selected next candidates should be ingested in
  ≤5-new-page batches after review.

## Field catalogue — analyst10 (CHN / TOP2000U / D1)

- Reported API count: **1052**
- Unique field IDs: **1052**
- Duplicates: **0**
- Dataset identity: all 1052 fields belong to `analyst10`
- Compatibility: 1052 observed `CHN TOP2000U D1` field-level observations
  (`observed_field_response`), no unverified observations
- Missing metadata: `name` is absent in API field records (1052); core
  metadata (`description`, `category`, `subcategory`, `type`, coverage,
  date coverage) present. `user_count` absent for 525, `alpha_count`
  absent for 795.
- Raw cache: 43 pages, offsets `0..1050` step `25`, contiguous, every page
  `count=1052`; raw unique IDs = 1052 = catalogue IDs.
- Catalogue validation: `validate_catalogue` returns no errors.
- Ingestion status: `completed` (pagination evidence verified; not merely
  row count).
- Backup files preserved:
  - `knowledge/fields/field_catalogue.json.pre_recovery.bak` (untouched)
  - `knowledge/fields/field_catalogue.json.pre_phase3_batch1.bak`

### analyst10 batch history (new interruption-safe ingestion)

| Batch | New offsets | New API pages | New fields added | Catalogue fields | Status |
|---|---|---|---|---|---|
| 1 | 425–525 | 5 | 125 | 550 | partial |
| 2 | 550–650 | 5 | 125 | 675 | partial |
| 3 | 675–775 | 5 | 125 | 800 | partial |
| 4 | 800–900 | 5 | 125 | 925 | partial |
| 5 | 925–1025 | 5 | 125 | 1050 | partial |
| 6 | 1050 | 1 | 2 | 1052 | completed |

Each batch replayed cached pages without API calls, requested at most 5 new
pages, persisted after every page, and recorded `api_offsets`,
`cached_offsets`, `records_collected`, `records_new`, `catalogue_field_count`
and status in `ingestion_history`. Legacy history entries (5) predate status
states and have no `status` field.

## API activity this phase

- Authentication: reused saved session; `/authentication` validation GET
  once per batch invocation (6). No Persona login.
- Field pages fetched: **26** new pages (all HTTP 200).
- Rate-limit events (HTTP 429): **0**.
- Simulation submissions: **0** (disabled).

## Other artefacts

- Unified research catalogue: `knowledge/research_catalogue/unified_catalogue.json`
  (75 datasets, 1052 fields, 1052 relationships, valid, 0 orphans,
  0 duplicate fields, 0 metadata conflicts).
- Field Scout: `knowledge/research_catalogue/field_scout_results.json`
  (1052 fields scored; metadata priority only).
- Hypotheses: `knowledge/hypotheses/hypotheses.json` (7 hypotheses generated;
  3 families skipped for lack of matching verified fields:
  volume/liquidity, sentiment, cross-category).
- Experiment ledger: 7 validated research candidates stored, all
  `simulation_status=not_submitted`; ledger migrated to extended schema.
- Reports: 12 Markdown reports in `reports/` after Phase 2 multi-region
  additions (including regional intelligence, sync status, field rule, and
  Phase 2 simulation evidence report).
