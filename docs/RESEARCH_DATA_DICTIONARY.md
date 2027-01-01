# Research Data Dictionary

## Profiles (`config/research.yaml`)

| Profile | Region | Universe | Delay |
|---|---|---|---|
| CHN | CHN | TOP2000U | 1 |
| ASI | ASI | TOP500 | 1 |

Observed account-specific configurations only; no other universe/delay
compatibility is assumed.

## Requested regions and generation config (`config/research.yaml`)

- `regions.requested`: CHN, ASI, USA, GLB, GBR, EUR, TWN, AMR, HKG, DEU, IND,
  ALL. Identifiers are uppercased; aliases normalize `Twn` -> `TWN`.
- `regions.discovery`: read-only `OPTIONS /simulations` and probe settings
  (`max_429_retries`, `backoff_seconds`, probe universes/delay).
- `alpha_generation`: `min_distinct_fields: 2`, `max_distinct_fields: 3`,
  `require_two_or_three_fields`, `require_verified_compatibility`,
  `forbid_duplicate_field_sets`, candidate/decay/neutralization defaults.

## Dataset catalogue (`knowledge/fields/dataset_catalogue.json`)

| Key | Meaning |
|---|---|
| `id`, `name`, `description` | Platform dataset identity |
| `category` / `category_id`, `subcategory` / `subcategory_id` | Taxonomy |
| `date_coverage`, `coverage` | Platform data-coverage metadata (0–1) |
| `value_score` | Platform metadata score — NOT alpha performance |
| `user_count`, `alpha_count`, `underutilized` | Usage metadata — NOT performance |
| `field_count` | Platform declared field count |
| `dataset_type`, `themes`, `date_updated`, `research_papers` | Metadata |
| `source_record` | Original API record preserved |
| `compatibility[]` | Dataset-level observations `{region, universe, delay, evidence}` |
| `metadata_conflicts[]` | Conflicting metadata detected across observations |

## Field catalogue (`knowledge/fields/field_catalogue.json`)

| Key | Meaning |
|---|---|
| `id` | Field ID (unique) |
| `dataset_id`, `dataset_name` | Parent dataset link |
| `category`/`_id`, `subcategory`/`_id` | Taxonomy |
| `type` | `MATRIX` (856) or `VECTOR` (196) in analyst10 |
| `description` | Human description |
| `date_coverage`, `coverage` | Coverage metadata |
| `user_count`, `alpha_count`, `pyramid_multiplier` | Usage / platform metadata |
| `themes`, `date_created`, `underutilized` | Metadata |
| `compatibility[]` | Field-level observations (never inherited from dataset) |
| `evidence` | Normalization evidence (`verified_api` etc.) |
| `metadata_conflicts[]` | Conflict records `{attribute, existing, incoming}` |
| `source_record` / `source_records[]` | Original API record(s) preserved |

Top-level `ingestion_history[]` run records (new format):

- `run_id`, `timestamp`, `started_at`, `updated_at`, `finished_at`
- `dataset_id`, `configuration {region, universe, delay}`, `page_size`
- `status`: `in_progress` | `rate_limited` | `failed` | `partial` | `completed`
- `reported_total`, `previous_reported_total`, `total_changed_from_previous`
- `pages_processed`, `api_pages`, `cached_pages`
- `offsets`, `api_offsets`, `cached_offsets`
- `records_collected` (unique records processed in the run),
  `records_from_api`, `records_from_cache`, `records_new` (newly added to
  catalogue this run), `duplicates_skipped`, `duplicate_ids`
- `configuration_complete` / `complete`, `completion_reason`, `error`
- `catalogue_field_count`, `dataset_field_count`

Top-level `ingestion_state` maps
`{REGION}_{UNIVERSE}_D{delay}/{dataset_id}` → latest status summary.

## Dataset priority report (`knowledge/research_catalogue/dataset_priority.json`)

Weights: research relevance 0.30, metadata completeness 0.15, coverage 0.15,
field catalogue size 0.15, configuration compatibility 0.15, exploration gap
0.10. Category order: Analyst estimates, Fundamental data, Valuation,
Earnings, Model and predictive data, Price and volume, Risk, Sentiment,
Institutions, Insiders, News, Macro. `score_semantics =
research_priority_score_not_alpha_performance`.

## Field Scout results (`knowledge/research_catalogue/field_scout_results.json`)

Weights: metadata quality 0.20, research relevance 0.30, coverage 0.20,
compatibility evidence 0.15, exploration priority 0.15.
`score_semantics = metadata_research_priority_not_alpha_return_prediction`.
Compatibility score: exact profile observation with evidence = 1.0; exact
without evidence = 0.5; other configuration only = 0.2; none = 0.0.

## Hypotheses (`knowledge/hypotheses/hypotheses.json`)

Families A–J: analyst estimate revisions, earnings surprise, fundamental
quality, relative valuation, price momentum, reversal, volume and liquidity,
predictive model signals, sentiment, cross-category combinations. Each
hypothesis records rationale, required/context fields, datasets, verified
operators, direction, neutralization/decay proposals, compatibility evidence,
limitations, priority and candidate expression fingerprint. Status is
`hypothesis`, `is_validated_alpha=false`, `alpha_validation_status=not_simulated`.

Hypotheses under Phase 2 carry `distinct_field_count`,
`field_count_rule: [2, 3]`, `field_count_compliant`, and
`field_compatibility_evidence`. Duplicate references to one field count once;
families without enough verified distinct fields are skipped with an explicit
reason.

## Regional intelligence (`knowledge/platform/regional_intelligence.json`)

Per-region entries carry `status` (`verified`, `metadata_only`, `unchecked`,
`unsupported`, `temporarily_unavailable`), `evidence_level`,
`complete_universe_discovery`, `delays`, `universes` (with observation
counts/evidence), `sources`, and `notes`. Absence of cached evidence never
proves `unsupported`. `sync_status.json` records last sync mode, network
request count, region statuses, verified regions, catalogue counts, and
limitations.

## Expression validation output

`valid`, original `expression` (never modified), `normalized_expression`
(fingerprint only), `fingerprint` (SHA-256 of whitespace-stripped expression),
`errors[]`, `warnings[]`, `operators`, `function_operators`,
`symbol_operators` (canonical catalogue names for +,-,*,/,comparisons, etc.),
`operator_count`, `operator_families`, `unknown_operators`, `fields`,
`field_details`, `field_types`, `unknown_fields`, `platform_identifiers`,
`constants_used`, `distinct_field_count`, `field_count_rule`,
`field_count_compliant`. Catalogue operators = 103; arithmetic symbols are
syntax aliases, not extra operators.

## Experiment ledger (`experiments/brain_research.db`)

Tables: `experiments`, `experiment_events`, `experiment_tags`,
`simulation_jobs`, `simulation_results`, `simulation_state`.

Key columns: `id`, `fingerprint` (unique simulation fingerprint from
expression + settings), `expression`, `hypothesis`, `hypothesis_id`, `region`,
`universe`, `delay`, `decay`, `neutralization`, `expression_fingerprint`,
`dataset_ids_json`, `field_ids_json`, `operator_ids_json`, `settings_json`,
`status`, `validation_status`, `validation_errors_json`, `rejection_reason`,
`simulation_status`, `simulation_metrics_json`, `source_catalogue_version`,
`research_rationale`, `notes`, `created_at`, `updated_at`.

Statuses: legacy uppercase + Phase 9 lifecycle `draft`, `validated`,
`rejected`, `ready_for_review`, `simulation_authorized`. Simulation job
statuses include `queued`, `submitting`, `submitted`, `running`, `completed`,
`failed`, `ambiguous`. Ambiguous POST outcomes additionally record
`SUBMISSION_UNKNOWN` event evidence and are counted as active concurrency.
Simulation configuration remains disabled/dry-run; authorization records a
human attestation only.

## Analytics metrics (`analytics/metrics.py`)

Performance metrics computed only from supplied series: Sharpe ratio,
total/annualized returns, max drawdown, turnover, fitness (explicit starting
formula documented in `FORMULAS`), correlation / self-correlation / production
correlation, group performance, robustness summary, parameter sensitivity.
`summarize_by_dimension(records, dimension)` groups stored records by
region/universe/configuration without imputing missing metrics.
`metric_semantics = performance_metrics_from_supplied_series_only`.
