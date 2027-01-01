# Simulation Report

Generated at: 2027-01-01T12:48:26.175450+00:00

## Policy

| Setting | Value |
|---|---|
| enabled | True |
| dry_run | False |
| max_submissions_per_run | 5 |
| max_submissions_per_batch | 5 |
| max_submissions_per_day | 100 |
| max_concurrent_simulations | 4 |
| require_human_approval | False |
| max_qualifying_alphas | 5 |
| target_sharpe | 2.0 |
| target_fitness | 1.0 |
| allowed_distinct_field_counts | (2, 3) |
| require_validated_expression | True |
| require_compatible_fields | True |
| require_verified_fields | True |
| require_compatible_configuration | True |
| require_unique_fingerprint | True |
| prevent_duplicate_active_jobs | True |
| prevent_duplicate_submissions | True |
| automatic_monitoring | True |
| automatic_result_collection | True |
| automatic_research_feedback | True |
| require_two_or_three_fields | True |
| use_submission_unknown_state | True |
| allow_automatic_submission | True |
| allow_alpha_submission | False |
| allow_live_trading | False |
| polling_interval_seconds | 10.0 |
| max_wait_seconds | 600.0 |
| live_submission_configured | True |
| config_path | /home/brianmuriiki/quantWorkflow/brain-research-phase1/config/research.yaml |

## Qualification progress

- Qualifying alphas found: **7 / 5**
- Remaining: 0
- Target reached: True
- Criteria: completed success, Sharpe > 2.0, Fitness > 1.0, distinct field counts [2, 3]

## Concurrency enforcement

- Configured max concurrent simulations: 4
- Active jobs: 4
- Remaining capacity: 0
- Limit reached: True
- Max per run/batch/day: 5/5/100

## Field rule

- Rule: exactly 2 or 3 distinct data fields
- Experiments inspected: 98
- Compliant: 89
- Non-compliant (historical/legacy): 9
- Distinct field count distribution: {1: 8, 2: 33, 3: 56, 4: 1}
- Phase 2 policy enforces rule: True

## Regional intelligence

- Requested regions: 12
- Verified regions: ALL, AMR, ASI, CHN, DEU, EUR, GBR, GLB, HKG, IND, KOR, USA
- Status summary: {'requested_count': 12, 'observed_total': 13, 'verified': 12, 'metadata_only': 0, 'unchecked': 0, 'unsupported': 1, 'temporarily_unavailable': 0}

## Sync status

- Last sync: 2027-01-01T12:05:16.670619+00:00
- Mode: cached_authenticated_options_schema
- Network requests: 0
- Region statuses: {'CHN': 'verified', 'ASI': 'verified', 'USA': 'verified', 'GLB': 'verified', 'GBR': 'verified', 'EUR': 'verified', 'TWN': 'unsupported', 'AMR': 'verified', 'HKG': 'verified', 'DEU': 'verified', 'IND': 'verified', 'ALL': 'verified'}
- Catalogues: {'field_count': 2300, 'dataset_count': 344, 'operator_count': 103, 'category_count': 17}

## Queue

- Paused: True
- Total jobs: 90
- Status counts: {'completed': 52, 'failed': 2, 'queued': 32, 'running': 4}

| Job | Experiment | Status | Simulation ID | Error |
|---|---|---|---|---|
| 1 | 8 | completed | oFMrZ6ze55O9HfuOo0jOpd | - |
| 2 | 9 | completed | 6NTjYelc5aWbhPBRbs18et | - |
| 3 | 10 | completed | 35rNzV2CX4l7ai4Fi1geFPm | - |
| 4 | 11 | completed | 1l6ahO9pz4Gx9ZtfeYiqjOg | - |
| 5 | 12 | completed | 2BlfWc42t4Jia54ePoBuXN8 | - |
| 6 | 13 | completed | 1Y4TuTcS94s9c0BRMcordcx | - |
| 7 | 14 | completed | 2q7jUf7bA52wa3I8o7qOgov | - |
| 8 | 15 | running | 1FwYNg1R64TO90VGrPlKQAQ | - |
| 9 | 16 | completed | 45095fdhj4GHculelDcDnWD | - |
| 10 | 17 | completed | 20JlZw3B25dHccA1a5rlMcD1 | - |
| 11 | 18 | failed | 4u9SuK9dB4yLcbPyxTuNvZz | simulation status FAIL |
| 12 | 19 | completed | 11b2uQeD75dwcsqei0U9SRF | - |
| 13 | 20 | completed | 2wayyN8A74BsbJv10OMU18aU | - |
| 14 | 21 | completed | 4wkV1jadn4YZbQF1hkuMFk3L | - |
| 15 | 22 | completed | 3Ymr3b4vo54a90o4Xcbnl8k | - |
| 16 | 23 | completed | m5B8Q3D35cQ8JJklzvDdIa | - |
| 17 | 24 | completed | 1KFWO061s4rvbGO4K689ui2 | - |
| 18 | 25 | completed | qlzoPcLk51hbobBN516XYU | - |
| 19 | 26 | completed | 1PfzQE5P84IRab0BPNzmxaD | - |
| 20 | 27 | queued | - | - |
| 21 | 28 | queued | - | - |
| 22 | 29 | queued | - | - |
| 23 | 30 | queued | - | - |
| 24 | 31 | completed | 9wkvqe634ROcdSVFO8Lmj9 | - |
| 25 | 32 | completed | 2FZ2Ox4SG5cK9VZLsR6VQo8 | - |
| 26 | 33 | queued | - | - |
| 27 | 34 | queued | - | - |
| 28 | 35 | queued | - | - |
| 29 | 36 | queued | - | - |
| 30 | 37 | completed | 5FB56h44jF8GceLeGCO27 | - |
| 31 | 38 | completed | uU08Qbxf5fe9dCGzANEnJB | - |
| 32 | 39 | completed | 3NcNGlcfk4kh97LYcAO8CgG | - |
| 33 | 40 | completed | 4BOQII6ue4pKa1YLK2iTOc2 | - |
| 34 | 41 | completed | 2s7JqE71K4LL9uXbpkbFIqZ | - |
| 35 | 42 | completed | 3VDJHEbcu4GMaE3YPzvphzM | - |
| 36 | 43 | completed | 4hP0HnGs4r88Ei11tXwdfmn | - |
| 37 | 44 | completed | 3gar3t6014kF92CR6tBbRkM | - |
| 38 | 45 | completed | 4qTSt1git4p19FQrjDRWPXZ | - |
| 39 | 46 | completed | 318uBX3wa4JlamexuoSUs4a | - |
| 40 | 47 | completed | 4clykVc9A4iPbhRKYQiPWdM | - |
| 41 | 49 | completed | JF8aefGq4WhbYY15sALBiq3 | - |
| 42 | 50 | completed | 3EzCRi3xY59m9bW10Kv6Izoy | - |
| 43 | 51 | completed | 1eefhV8Mh4mCczGQBpv0rUR | - |
| 44 | 52 | completed | 4CO3zq3jk4jZbT6GgPnqnkf | - |
| 45 | 53 | completed | 45fVN82PO4sic1akWbQfPW3 | - |
| 46 | 54 | completed | 4A0Oet4jq4kMa3gKYp3s45q | - |
| 47 | 55 | completed | 5X3iu4oF4xrazSM3DTIGzY | - |
| 48 | 56 | completed | tMXVcaxc4GJa1b4DFpCtEm | - |
| 49 | 57 | completed | 14SUwKfs14Iv9kRlwnr1FmH | - |
| 50 | 58 | queued | - | - |
| 51 | 59 | queued | - | - |
| 52 | 60 | queued | - | - |
| 53 | 61 | queued | - | - |
| 54 | 62 | queued | - | - |
| 55 | 63 | queued | - | - |
| 56 | 64 | queued | - | - |
| 57 | 65 | queued | - | - |
| 58 | 66 | queued | - | - |
| 59 | 67 | queued | - | - |
| 60 | 68 | queued | - | - |
| 61 | 69 | queued | - | - |
| 62 | 70 | completed | 1h93d25hA4v9cAoRu77CAjJ | - |
| 63 | 71 | completed | Gw9zF2UK4oz9dgauJgzWPh | - |
| 64 | 72 | completed | 1PapECeGF4zt9e4xxy3krIj | - |
| 65 | 73 | completed | 2aA0Vwca652o8KF8SciqioQ | - |
| 66 | 74 | running | 2FcnS06nz4x6cJ1K3Oiw0n7 | - |
| 67 | 75 | completed | 28hz9j73L4wxbdkmMXlGU39 | - |
| 68 | 76 | failed | HX6bO7Kb4y1bWiXnjjctVl | simulation status FAIL |
| 69 | 77 | completed | 3AiC97cLG54McxDj74cqe15 | - |
| 70 | 78 | completed | 1VNVhGeFo4Ml9EC1hcdywjSE | - |
| 71 | 79 | completed | 1Pgont1ge4vF9FlCmH1EfaY | - |
| 72 | 80 | completed | 1kPtxM96X4x49vn1ekIfAtnU | - |
| 73 | 81 | completed | oK2x7ed54Ea8wL5JRRO7T1 | - |
| 74 | 82 | completed | 1dEVPo5z84L6c2XOgLfBF8M | - |
| 75 | 83 | completed | 2ePSPF9gk4Ag9n6oIRAUUgj | - |
| 76 | 84 | completed | LY4QN6Hm5dsbERNB4SBsVb | - |
| 77 | 85 | running | 433EvCfBg5cKbls1S9wV2Ab | - |
| 78 | 86 | queued | - | - |
| 79 | 87 | queued | - | - |
| 80 | 88 | queued | - | - |
| 81 | 89 | running | 4cLzLzfjB4lf9of17vZNSUDt | - |
| 82 | 90 | queued | - | - |
| 83 | 91 | queued | - | - |
| 84 | 92 | queued | - | - |
| 85 | 93 | queued | - | - |
| 86 | 94 | queued | - | - |
| 87 | 95 | queued | - | - |
| 88 | 96 | queued | - | - |
| 89 | 97 | queued | - | - |
| 90 | 98 | queued | - | - |

## Results summary

- Total results: 54
- Classification counts: {'ERROR': 2, 'NEEDS_IMPROVEMENT': 46, 'PROMISING': 1, 'REJECTED': 5, 'SIMULATED': 0}
- Missing metric counts: {'drawdown': 2, 'fitness': 2, 'production_correlation': 54, 'returns': 2, 'self_correlation': 54, 'sharpe': 2, 'turnover': 2}
- Failed target counts: {'fitness': 48, 'sharpe': 51, 'turnover': 6}
- Error reason counts: {'simulation status FAIL': 2}

### Metric availability (recorded values only)

| Metric | Count | Mean | Min | Max |
|---|---|---|---|---|
| sharpe | 52 | 1.1394230769230769 | -0.72 | 3.44 |
| fitness | 52 | 0.7676923076923077 | -0.42 | 2.79 |
| returns | 52 | 0.04807307692307693 | -0.0425 | 0.13 |
| turnover | 52 | 0.18255384615384618 | 0.0047 | 0.61 |
| drawdown | 52 | 0.11973653846153846 | 0.0239 | 0.5235 |
| self_correlation | 0 | None | None | None |
| production_correlation | 0 | None | None | None |

## Results

| Result | Experiment | Classification | Alpha ID | Available metrics | Missing metrics |
|---|---|---|---|---|---|
| 1 | 8 | REJECTED | 78mrrKRx | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 2 | 10 | NEEDS_IMPROVEMENT | mL7NGkb2 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 3 | 9 | NEEDS_IMPROVEMENT | WjzR513x | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 4 | 11 | NEEDS_IMPROVEMENT | GrzNZvZG | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 5 | 12 | NEEDS_IMPROVEMENT | 3qPO8vN0 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 6 | 13 | NEEDS_IMPROVEMENT | 9qM3NNGo | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 7 | 14 | REJECTED | xAGpZm8q | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 8 | 18 | ERROR | - | - | sharpe, fitness, returns, turnover, drawdown, self_correlation, production_correlation |
| 9 | 17 | NEEDS_IMPROVEMENT | RRzxAWgg | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 10 | 16 | NEEDS_IMPROVEMENT | e7GM68r6 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 11 | 19 | NEEDS_IMPROVEMENT | vRG7On8a | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 12 | 20 | NEEDS_IMPROVEMENT | zqG7rW2V | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 13 | 23 | NEEDS_IMPROVEMENT | 78mPYPGb | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 14 | 22 | NEEDS_IMPROVEMENT | omGjP7WJ | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 15 | 24 | NEEDS_IMPROVEMENT | GrzjXkrZ | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 16 | 21 | PROMISING | QPzRO7kK | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 17 | 25 | NEEDS_IMPROVEMENT | 6X06og85 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 18 | 26 | NEEDS_IMPROVEMENT | 78mPvO1O | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 19 | 37 | NEEDS_IMPROVEMENT | zqG7G69o | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 20 | 38 | NEEDS_IMPROVEMENT | MPzvzlb8 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 21 | 39 | NEEDS_IMPROVEMENT | pwGbGadg | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 22 | 31 | NEEDS_IMPROVEMENT | O0zdVEbg | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 23 | 40 | NEEDS_IMPROVEMENT | xAG7WMGW | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 24 | 32 | NEEDS_IMPROVEMENT | xAG756gg | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 25 | 41 | NEEDS_IMPROVEMENT | 3qPm2xng | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 26 | 42 | NEEDS_IMPROVEMENT | O0zd2xw1 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 27 | 43 | NEEDS_IMPROVEMENT | wpG7vEzx | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 28 | 45 | REJECTED | WjzrxxkN | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 29 | 46 | REJECTED | 1YK328Ym | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 30 | 44 | NEEDS_IMPROVEMENT | 3qPmOw7e | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 31 | 49 | NEEDS_IMPROVEMENT | P0zLbjjw | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 32 | 50 | NEEDS_IMPROVEMENT | pwGbkERV | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 33 | 51 | NEEDS_IMPROVEMENT | LLzowd39 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 34 | 47 | NEEDS_IMPROVEMENT | P0zLmagE | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 35 | 52 | NEEDS_IMPROVEMENT | rKGaMzd9 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 36 | 53 | REJECTED | 2r6VoRJ6 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 37 | 54 | NEEDS_IMPROVEMENT | xAG7pd9J | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 38 | 56 | NEEDS_IMPROVEMENT | 88JWW5a7 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 39 | 57 | NEEDS_IMPROVEMENT | 585KKW36 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 40 | 70 | NEEDS_IMPROVEMENT | e7GMMORz | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 41 | 55 | NEEDS_IMPROVEMENT | vRG77vYd | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 42 | 71 | NEEDS_IMPROVEMENT | gJGNNaqQ | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 43 | 73 | NEEDS_IMPROVEMENT | A1zXXmLW | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 44 | 72 | NEEDS_IMPROVEMENT | blz0m32p | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 45 | 75 | NEEDS_IMPROVEMENT | d5zJMW0j | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 46 | 76 | ERROR | - | - | sharpe, fitness, returns, turnover, drawdown, self_correlation, production_correlation |
| 47 | 77 | NEEDS_IMPROVEMENT | KPzAoWbz | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 48 | 78 | NEEDS_IMPROVEMENT | d5zJGqg2 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 49 | 80 | NEEDS_IMPROVEMENT | 585KXvnN | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 50 | 81 | NEEDS_IMPROVEMENT | npqGE6ax | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 51 | 79 | NEEDS_IMPROVEMENT | 0mgZJZv6 | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 52 | 83 | NEEDS_IMPROVEMENT | xAG7Jg5W | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 53 | 82 | NEEDS_IMPROVEMENT | QPzRwlAr | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |
| 54 | 84 | NEEDS_IMPROVEMENT | E5zn9MYR | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |

## Evidence-based feedback

- **promising_candidates_require_robustness_review**: 1 result(s) met all currently available research targets. Review out-of-sample and robustness evidence before any further action; do not select on in-sample metrics alone. (results=[16], experiments=[21])
- **targeted_expression_refinement**: 46 result(s) failed at least one available research target: fitness (48), sharpe (51), turnover (6). Preserve the economic hypothesis and refine structurally rather than cosmetically. (results=[2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 14, 15, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 30, 31, 32, 33, 34, 35, 37, 38, 39, 40, 41, 42, 43, 44, 45, 47, 48, 49, 50, 51, 52, 53, 54], experiments=[9, 10, 11, 12, 13, 16, 17, 19, 20, 22, 23, 24, 25, 26, 31, 32, 37, 38, 39, 40, 41, 42, 43, 44, 47, 49, 50, 51, 52, 54, 55, 56, 57, 70, 71, 72, 73, 75, 77, 78, 79, 80, 81, 82, 83, 84])
- **negative_evidence_hypothesis_review**: 5 result(s) were classified REJECTED due to non-positive Sharpe evidence. Re-examine the original economic hypothesis before reusing the same structure. (results=[1, 7, 28, 29, 36], experiments=[8, 14, 45, 46, 53])
- **resolve_simulation_errors**: 2 simulation result(s) ended in ERROR. Resolve platform/expression error causes before drawing performance conclusions. (results=[8, 46], experiments=[18, 76])
- **metric_coverage_gap**: Some metrics were not supplied by the API and remain unavailable: drawdown (2), fitness (2), production_correlation (54), returns (2), self_correlation (54), sharpe (2), turnover (2). They were recorded as missing, not estimated. (results=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54], experiments=None)
- **regional_universe_coverage**: Observed evidence covers regions {'ASI': 17, 'CHN': 2, 'USA': 35} and universes {'MINVOL1M': 17, 'TOP2000U': 2, 'TOP3000': 35}. Unobserved regions/universes remain unverified and require explicit evidence before simulation claims are made. (results=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54], experiments=None)

_Evidence basis: local stored simulation_results only; missing metrics are not estimated._
