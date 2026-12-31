# Experiment Summary Report

Generated: 2026-12-31T18:57:35.285440+00:00


- Experiments recorded: 8
- Simulation submission remains disabled; no simulation results are invented.

## Status counts

| Status | Experiments |
| --- | --- |
| validated | 8 |

## Simulation status counts

| Simulation status | Experiments |
| --- | --- |
| not_submitted | 8 |

## Experiments

| ID | Hypothesis | Status | Simulation status | Region | Universe | Delay | Fingerprint | Expression |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | H-A-b95c551d | validated | not_submitted | CHN | TOP2000U | 1 | 70adef5639be1a02 | ts_zscore(ts_delta(gross_margin_update_from_actual, 20), 252) |
| 2 | H-B-c4c9f4ba | validated | not_submitted | CHN | TOP2000U | 1 | 485e82269b48b6a5 | ts_zscore(ts_mean(anl10_nerfy1_pred_surps_v0_3958, 20), 252) |
| 3 | H-E-434ee628 | validated | not_submitted | CHN | TOP2000U | 1 | 7cb53dfea2385e58 | ts_rank(ts_delta(anl10_prrrevise_ratio_to_close_fy1_3533, 20), 252) |
| 4 | H-C-096bdf6a | validated | not_submitted | CHN | TOP2000U | 1 | 5db3e6720b43a560 | rank(ts_zscore(anl10_navff_3424, 252)) |
| 5 | H-F-9699d9c3 | validated | not_submitted | CHN | TOP2000U | 1 | c0481691ac11e272 | -ts_zscore(ts_delta(anl10_prrrevise_ratio_to_close_fy1_3533, 20), 252) |
| 6 | H-D-eb704a74 | validated | not_submitted | CHN | TOP2000U | 1 | 095b8a18ae12a71b | group_rank(ts_zscore(actual_update_flag_bps, 252), subindustry) |
| 7 | H-H-fdb4803c | validated | not_submitted | CHN | TOP2000U | 1 | fdce9f373a5b7a39 | rank(ts_mean(anl10_smartest_gps_ff, 20)) |
| 8 | H-OP-INNOV-BREADTH-01 | validated | not_submitted | CHN | TOP2000U | 1 | 85a8b1431040a5af | group_rank(ts_mean((anl10_analyst_innovation_bps_innovate_increase_fy1 - anl10_analyst_innovation_bps_innovate_decrease_fy1) / (anl10_analyst_innovation_bps_innovate_increase_fy1 + anl10_analyst_innovation_bps_innovate_decrease_fy1 + anl10_analyst_innovation_bps_normal_increase_fy1 + anl10_analyst_innovation_bps_normal_decrease_fy1 + 1), 20), subindustry) |
