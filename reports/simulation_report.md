# Simulation Report

Generated at: 2026-12-31T19:31:17.276341+00:00

## Policy

| Setting | Value |
|---|---|
| enabled | True |
| dry_run | False |
| max_submissions_per_run | 3 |
| max_submissions_per_day | 20 |
| max_concurrent_simulations | 1 |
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
- Total jobs: 1
- Status counts: {'completed': 1}

| Job | Experiment | Status | Simulation ID | Error |
|---|---|---|---|---|
| 1 | 8 | completed | oFMrZ6ze55O9HfuOo0jOpd | - |

## Results summary

- Total results: 1
- Classification counts: {'ERROR': 0, 'NEEDS_IMPROVEMENT': 0, 'PROMISING': 0, 'REJECTED': 1, 'SIMULATED': 0}
- Missing metric counts: {'production_correlation': 1, 'self_correlation': 1}
- Failed target counts: {'fitness': 1, 'sharpe': 1}
- Error reason counts: {}

### Metric availability (recorded values only)

| Metric | Count | Mean | Min | Max |
|---|---|---|---|---|
| sharpe | 1 | -0.61 | -0.61 | -0.61 |
| fitness | 1 | -0.22 | -0.22 | -0.22 |
| returns | 1 | -0.0248 | -0.0248 | -0.0248 |
| turnover | 1 | 0.1823 | 0.1823 | 0.1823 |
| drawdown | 1 | 0.3699 | 0.3699 | 0.3699 |
| self_correlation | 0 | None | None | None |
| production_correlation | 0 | None | None | None |

## Results

| Result | Experiment | Classification | Alpha ID | Available metrics | Missing metrics |
|---|---|---|---|---|---|
| 1 | 8 | REJECTED | 78mrrKRx | sharpe, fitness, returns, turnover, drawdown | self_correlation, production_correlation |

## Evidence-based feedback

- **negative_evidence_hypothesis_review**: 1 result(s) were classified REJECTED due to non-positive Sharpe evidence. Re-examine the original economic hypothesis before reusing the same structure. (results=[1], experiments=[8])
- **metric_coverage_gap**: Some metrics were not supplied by the API and remain unavailable: production_correlation (1), self_correlation (1). They were recorded as missing, not estimated. (results=[1], experiments=None)

_Evidence basis: local stored simulation_results only; missing metrics are not estimated._
