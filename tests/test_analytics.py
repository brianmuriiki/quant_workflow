import math

import pytest

from brain_research.analytics.metrics import (
    METRIC_SEMANTICS,
    analyze_simulation_series,
    annualized_return,
    correlation,
    extract_simulation_metrics,
    fitness_score,
    group_performance,
    max_drawdown,
    parameter_sensitivity,
    production_correlation,
    robustness_summary,
    self_correlation,
    sharpe_ratio,
    total_return,
    turnover_metrics,
)


def test_sharpe_and_returns():
    returns = [0.01, 0.02, -0.01, 0.015]
    sharpe = sharpe_ratio(returns, periods_per_year=252)
    assert sharpe is not None
    assert sharpe > 0
    assert total_return(returns) == pytest.approx(
        (1.01 * 1.02 * 0.99 * 1.015) - 1.0
    )
    assert annualized_return(returns, 252) == pytest.approx(
        (1.0 + total_return(returns)) ** (252 / 4) - 1.0
    )


def test_sharpe_none_for_zero_variance_or_short():
    assert sharpe_ratio([0.01, 0.01, 0.01]) is None
    assert sharpe_ratio([0.01]) is None
    with pytest.raises(ValueError):
        sharpe_ratio([])
    with pytest.raises(ValueError):
        sharpe_ratio([0.1, float("nan")])


def test_max_drawdown():
    result = max_drawdown([0.1, -0.2, 0.05])
    assert result["max_drawdown"] == pytest.approx(-0.2)
    assert result["peak_index"] == 1
    assert result["trough_index"] == 2
    assert max_drawdown([0.01, 0.02])["max_drawdown"] == 0.0


def test_turnover_and_fitness():
    turnover = turnover_metrics([0.1, 0.3, 0.2], periods_per_year=252)
    assert turnover["mean_turnover"] == pytest.approx(0.2)
    assert turnover["annualized_turnover"] == pytest.approx(50.4)

    assert fitness_score(2.0, 0.5, 0.5) == pytest.approx(
        2.0 * math.sqrt(0.5 / 0.5)
    )
    # Floor applies when turnover is tiny.
    assert fitness_score(2.0, 0.5, 0.01) == pytest.approx(
        2.0 * math.sqrt(0.5 / 0.125)
    )
    assert fitness_score(None, 0.5, 0.5) is None


def test_correlations():
    first = [0.01, 0.02, 0.03, 0.04]
    second = [0.02, 0.04, 0.06, 0.08]
    assert correlation(first, second) == pytest.approx(1.0)
    assert self_correlation(first, second) == pytest.approx(1.0)
    assert production_correlation(first, second) == pytest.approx(1.0)
    assert correlation(first, [0.01, 0.01, 0.01, 0.01]) is None
    with pytest.raises(ValueError):
        correlation(first, second[:2])


def test_group_performance_and_robustness():
    groups = group_performance({
        "region_a": [0.01, 0.02, -0.01],
        "empty": [],
    })
    assert groups["region_a"]["observation_count"] == 3
    assert groups["region_a"]["sharpe"] is not None
    assert groups["empty"] == {"observation_count": 0}

    summary = robustness_summary([0.5, 1.0, 1.5])
    assert summary["count"] == 3
    assert summary["mean"] == pytest.approx(1.0)
    assert summary["min"] == 0.5
    assert summary["max"] == 1.5
    assert summary["positive_fraction"] == 1.0
    assert robustness_summary([])["mean"] is None


def test_parameter_sensitivity_ignores_missing_values():
    result = parameter_sensitivity({
        "d=10": {"sharpe": 1.0},
        "d=20": {"sharpe": 2.0},
        "d=30": {"sharpe": None},
    })
    assert result["metric"] == "sharpe"
    assert result["parameters"]["d=30"] is None
    assert result["summary"]["count"] == 2
    assert result["summary"]["mean"] == pytest.approx(1.5)


def test_extract_simulation_metrics_does_not_fabricate():
    raw = {
        "sharpe": 1.4,
        "fitness": 1.1,
        "turnover": 0.12,
        "longCount": 100,
    }
    extracted = extract_simulation_metrics(raw)
    assert extracted["metrics"]["sharpe"] == 1.4
    assert extracted["metrics"]["long_count"] == 100
    assert "drawdown" in extracted["missing_metrics"]
    assert "returns" in extracted["missing_metrics"]
    assert extracted["metric_semantics"] == METRIC_SEMANTICS
    assert extract_simulation_metrics(None) is None


def test_analyze_series_keeps_metric_semantics_separate():
    result = analyze_simulation_series(
        [0.01, 0.02, -0.005, 0.015],
        [0.1, 0.2, 0.15, 0.12],
    )
    assert result["metric_semantics"] == METRIC_SEMANTICS
    assert result["observation_count"] == 4
    assert result["sharpe"] is not None
    assert result["turnover"]["mean_turnover"] == pytest.approx(0.1425)
    assert result["fitness"] is not None
    assert "formulas" in result
    assert "no fabricated" in result["note"].lower()
