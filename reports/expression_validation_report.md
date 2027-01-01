# Expression Validation Report

Generated: 2027-01-01T10:52:34.462508+00:00


- Expressions reviewed: 15
- Valid: 15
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
|  | H-ASI-MALTA-01 | group_neutralize(ts_mean(mdl250_malta_eq_score, 5), subindustry) | valid |  |
|  | H-ASI-MALTA-REV-02 | group_neutralize(add(rank(mdl250_malta_eq_score), rank(analyst_revision_score_5d_long)), subindustry) | valid |  |
|  | H-ASI-TRISIG-05 | group_neutralize(add(add(rank(mdl250_malta_eq_score), rank(analyst_revision_score_5d_long)), rank(mdl39_d1_val_mo_region_rank)), subindustry) | valid |  |
|  | H-ASI-VALMOM-03 | group_neutralize(add(mdl39_d1_val_mo_region_rank, mdl39_d1_price_mo_region_rank), subindustry) | valid |  |
|  | H-ASI-QUALVAL-04 | group_neutralize(add(rank(earnings_quality_score_current), rank(industry_relative_valuation_score)), subindustry) | valid |  |
|  | H-A-c24e317a | group_neutralize(add(rank(ts_zscore(ts_delta(gross_margin_update_from_actual, 20), 252)), rank(ts_zscore(ts_delta(gross_margin_update_from_performance, 20), 252))), subindustry) | valid |  |
|  | H-A-fe131242 | group_neutralize(add(rank(ts_zscore(ts_delta(analyst_revision_score_5d_long, 20), 252)), rank(ts_zscore(ts_delta(earnings_quality_score_current, 20), 252))), subindustry) | valid |  |
