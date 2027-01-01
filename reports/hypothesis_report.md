# Research Hypothesis Report

Generated: 2027-01-01T03:48:08.414901+00:00


Hypotheses are metadata-grounded research candidates, not validated alphas. Profitability is unproven without authorized simulation evidence.

- Hypotheses generated: 7

## Family status

| Code | Family | Status | Reason | Hypotheses |
| --- | --- | --- | --- | --- |
| A | Analyst estimate revisions | generated |  | H-A-b95c551d |
| B | Earnings surprise | generated |  | H-B-c4c9f4ba |
| C | Fundamental quality | generated |  | H-C-096bdf6a |
| D | Relative valuation | generated |  | H-D-eb704a74 |
| E | Price momentum | generated |  | H-E-434ee628 |
| F | Reversal | generated |  | H-F-9699d9c3 |
| G | Volume and liquidity | skipped | no_matching_verified_fields |  |
| H | Predictive model signals | generated |  | H-H-fdb4803c |
| I | Sentiment | skipped | no_matching_verified_fields |  |
| J | Cross-category combinations | skipped | need_two_categories_with_verified_compatibility |  |

## Hypotheses

| ID | Family | Fields | Operators | Research priority | Candidate expression | Alpha validation status |
| --- | --- | --- | --- | --- | --- | --- |
| H-A-b95c551d | Analyst estimate revisions | gross_margin_update_from_actual | ts_zscore, ts_delta | high | ts_zscore(ts_delta(gross_margin_update_from_actual, 20), 252) | not_simulated |
| H-B-c4c9f4ba | Earnings surprise | anl10_nerfy1_pred_surps_v0_3958 | ts_zscore, ts_mean | high | ts_zscore(ts_mean(anl10_nerfy1_pred_surps_v0_3958, 20), 252) | not_simulated |
| H-C-096bdf6a | Fundamental quality | anl10_navff_3424 | rank, ts_zscore | high | rank(ts_zscore(anl10_navff_3424, 252)) | not_simulated |
| H-D-eb704a74 | Relative valuation | actual_update_flag_bps | group_rank, ts_zscore | high | group_rank(ts_zscore(actual_update_flag_bps, 252), subindustry) | not_simulated |
| H-E-434ee628 | Price momentum | anl10_prrrevise_ratio_to_close_fy1_3533 | ts_rank, ts_delta | high | ts_rank(ts_delta(anl10_prrrevise_ratio_to_close_fy1_3533, 20), 252) | not_simulated |
| H-F-9699d9c3 | Reversal | anl10_prrrevise_ratio_to_close_fy1_3533 | ts_zscore, ts_delta | high | -ts_zscore(ts_delta(anl10_prrrevise_ratio_to_close_fy1_3533, 20), 252) | not_simulated |
| H-H-fdb4803c | Predictive model signals | anl10_smartest_gps_ff | rank, ts_mean | high | rank(ts_mean(anl10_smartest_gps_ff, 20)) | not_simulated |
