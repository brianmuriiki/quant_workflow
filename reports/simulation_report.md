# Simulation Report

Generated at: 2026-12-31T20:32:26.976475+00:00

## Policy

| Setting | Value |
|---|---|
| enabled | True |
| dry_run | False |
| max_submissions_per_run | 5 |
| max_submissions_per_day | 20 |
| max_concurrent_simulations | 2 |
| require_validated_expression | True |
| require_compatible_fields | True |
| require_unique_fingerprint | True |
| allow_automatic_submission | True |
| allow_alpha_submission | False |
| allow_live_trading | False |
| polling_interval_seconds | 10.0 |
| max_wait_seconds | 600.0 |
| live_submission_configured | True |
| config_path | /home/brianmuriiki/quantWorkflow/brain-research-phase1/config/research.yaml |

## Queue

- Paused: False
- Total jobs: 6
- Status counts: {'completed': 6}

| Job | Experiment | Status | Simulation ID | Error |
|---|---|---|---|---|
| 1 | 8 | completed | oFMrZ6ze55O9HfuOo0jOpd | - |
| 2 | 9 | completed | 6NTjYelc5aWbhPBRbs18et | - |
| 3 | 10 | completed | 35rNzV2CX4l7ai4Fi1geFPm | - |
| 4 | 11 | completed | 1l6ahO9pz4Gx9ZtfeYiqjOg | - |
| 5 | 12 | completed | 2BlfWc42t4Jia54ePoBuXN8 | - |
| 6 | 13 | completed | 1Y4TuTcS94s9c0BRMcordcx | - |

## Results summary

- Total results: 6
- Classification counts: {'ERROR': 0, 'NEEDS_IMPROVEMENT': 5, 'PROMISING': 0, 'REJECTED': 1, 'SIMULATED': 0}
- Missing metric counts: {'production_correlation': 6, 'self_correlation': 6}
- Failed target counts: {'fitness': 6, 'sharpe': 6}
- Error reason counts: {}

### Metric availability (recorded values only)

| Metric | Count | Mean | Min | Max |
|---|---|---|---|---|
| sharpe | 6 | 1.1916666666666667 | -0.61 | 2.05 |
| fitness | 6 | 0.9400000000000001 | -0.22 | 1.79 |
| returns | 6 | 0.05368333333333333 | -0.0248 | 0.0952 |
| turnover | 6 | 0.08978333333333333 | 0.0289 | 0.1823 |
| drawdown | 6 | 0.13101666666666667 | 0.0612 | 0.3699 |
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

## Evidence-based feedback

- **targeted_expression_refinement**: 5 result(s) failed at least one available research target: fitness (6), sharpe (6). Preserve the economic hypothesis and refine structurally rather than cosmetically. (results=[2, 3, 4, 5, 6], experiments=[9, 10, 11, 12, 13])
- **negative_evidence_hypothesis_review**: 1 result(s) were classified REJECTED due to non-positive Sharpe evidence. Re-examine the original economic hypothesis before reusing the same structure. (results=[1], experiments=[8])
- **metric_coverage_gap**: Some metrics were not supplied by the API and remain unavailable: production_correlation (6), self_correlation (6). They were recorded as missing, not estimated. (results=[1, 2, 3, 4, 5, 6], experiments=None)

_Evidence basis: local stored simulation_results only; missing metrics are not estimated._
