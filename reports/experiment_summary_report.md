# Experiment Summary Report

Generated: 2027-01-01T10:52:34.464346+00:00


- Experiments recorded: 15
- Simulation submission remains disabled; no simulation results are invented.

## Status counts

| Status | Experiments |
| --- | --- |
| validated | 15 |

## Simulation status counts

| Simulation status | Experiments |
| --- | --- |
| needs_improvement | 5 |
| not_submitted | 7 |
| rejected | 2 |
| submitted | 1 |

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
| 8 | H-OP-INNOV-BREADTH-01 | validated | rejected | CHN | TOP2000U | 1 | 85a8b1431040a5af | group_rank(ts_mean((anl10_analyst_innovation_bps_innovate_increase_fy1 - anl10_analyst_innovation_bps_innovate_decrease_fy1) / (anl10_analyst_innovation_bps_innovate_increase_fy1 + anl10_analyst_innovation_bps_innovate_decrease_fy1 + anl10_analyst_innovation_bps_normal_increase_fy1 + anl10_analyst_innovation_bps_normal_decrease_fy1 + 1), 20), subindustry) |
| 9 | H-ASI-MALTA-01 | validated | needs_improvement | ASI | MINVOL1M | 1 | b26362716adec665 | group_neutralize(ts_mean(mdl250_malta_eq_score, 5), subindustry) |
| 10 | H-ASI-MALTA-REV-02 | validated | needs_improvement | ASI | MINVOL1M | 1 | 75c5d97f9d8a1787 | group_neutralize(add(rank(mdl250_malta_eq_score), rank(analyst_revision_score_5d_long)), subindustry) |
| 11 | H-ASI-TRISIG-05 | validated | needs_improvement | ASI | MINVOL1M | 1 | 71380bba2dffb68a | group_neutralize(add(add(rank(mdl250_malta_eq_score), rank(analyst_revision_score_5d_long)), rank(mdl39_d1_val_mo_region_rank)), subindustry) |
| 12 | H-ASI-VALMOM-03 | validated | needs_improvement | ASI | MINVOL1M | 1 | 9afbe5a917af081f | group_neutralize(add(mdl39_d1_val_mo_region_rank, mdl39_d1_price_mo_region_rank), subindustry) |
| 13 | H-ASI-QUALVAL-04 | validated | needs_improvement | ASI | MINVOL1M | 1 | 2162d5eadf45fb92 | group_neutralize(add(rank(earnings_quality_score_current), rank(industry_relative_valuation_score)), subindustry) |
| 14 | H-A-c24e317a | validated | rejected | CHN | TOP2000U | 1 | f9e058c8786bf3f7 | group_neutralize(add(rank(ts_zscore(ts_delta(gross_margin_update_from_actual, 20), 252)), rank(ts_zscore(ts_delta(gross_margin_update_from_performance, 20), 252))), subindustry) |
| 15 | H-A-fe131242 | validated | submitted | ASI | MINVOL1M | 1 | f5eeac2b41d83998 | group_neutralize(add(rank(ts_zscore(ts_delta(analyst_revision_score_5d_long, 20), 252)), rank(ts_zscore(ts_delta(earnings_quality_score_current, 20), 252))), subindustry) |
