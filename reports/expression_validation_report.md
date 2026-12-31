# Expression Validation Report

Generated: 2026-12-31T18:57:35.284636+00:00


- Expressions reviewed: 8
- Valid: 8
- Invalid/Rejected: 0

## Results

| Experiment | Hypothesis | Expression | Validation | Errors |
| --- | --- | --- | --- | --- |
|  | H-A-b95c551d | ts_zscore(ts_delta(gross_margin_update_from_actual, 20), 252) | valid |  |
|  | H-B-c4c9f4ba | ts_zscore(ts_mean(anl10_nerfy1_pred_surps_v0_3958, 20), 252) | valid |  |
|  | H-E-434ee628 | ts_rank(ts_delta(anl10_prrrevise_ratio_to_close_fy1_3533, 20), 252) | valid |  |
|  | H-C-096bdf6a | rank(ts_zscore(anl10_navff_3424, 252)) | valid |  |
|  | H-F-9699d9c3 | -ts_zscore(ts_delta(anl10_prrrevise_ratio_to_close_fy1_3533, 20), 252) | valid |  |
|  | H-D-eb704a74 | group_rank(ts_zscore(actual_update_flag_bps, 252), subindustry) | valid |  |
|  | H-H-fdb4803c | rank(ts_mean(anl10_smartest_gps_ff, 20)) | valid |  |
|  | H-OP-INNOV-BREADTH-01 | group_rank(ts_mean((anl10_analyst_innovation_bps_innovate_increase_fy1 - anl10_analyst_innovation_bps_innovate_decrease_fy1) / (anl10_analyst_innovation_bps_innovate_increase_fy1 + anl10_analyst_innovation_bps_innovate_decrease_fy1 + anl10_analyst_innovation_bps_normal_increase_fy1 + anl10_analyst_innovation_bps_normal_decrease_fy1 + 1), 20), subindustry) | valid |  |
