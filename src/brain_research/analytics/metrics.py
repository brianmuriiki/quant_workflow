"""Performance analytics for future authorized simulation results.

This module contains pure calculations only. It never invents simulation
results, never fills missing metrics with default numbers, and keeps
performance metrics strictly separate from metadata/research scores.
"""

from __future__ import annotations

import math
from statistics import mean, pstdev, stdev

METRIC_SEMANTICS = "performance_metrics_from_supplied_series_only"

FORMULAS = {
    "sharpe": (
        "mean(period_returns) / sample_stdev(period_returns) * "
        "sqrt(periods_per_year); risk_free assumed 0 unless supplied."
    ),
    "annualized_return": (
        "(prod(1 + period_returns)) ** (periods_per_year / n) - 1."
    ),
    "turnover_annualized": "mean(period_turnover) * periods_per_year.",
    "fitness": (
        "sharpe * sqrt(abs(annual_return) / max(abs(turnover), "
        "turnover_floor)). Explicit starting approximation; confirm "
        "against platform definitions before relying on it."
    ),
    "max_drawdown": (
        "Minimum cumulative equity ratio relative to prior peak."
    ),
    "self_correlation": "Pearson correlation of daily returns.",
    "production_correlation": "Pearson correlation of daily returns.",
}


def _validate_returns(returns):
    if not isinstance(returns, (list, tuple)) or len(returns) < 1:
        raise ValueError("At least one return observation is required.")

    values = []

    for value in returns:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Returns must be numeric.")
        if not math.isfinite(value):
            raise ValueError("Returns must be finite.")
        values.append(float(value))

    return values


def sharpe_ratio(
    returns,
    periods_per_year=252,
    risk_free_per_period=0.0,
):
    values = _validate_returns(returns)
    excess = [value - risk_free_per_period for value in values]

    if len(excess) < 2:
        return None

    standard_deviation = stdev(excess)

    if standard_deviation == 0:
        return None

    return (
        mean(excess) / standard_deviation
    ) * math.sqrt(periods_per_year)


def total_return(returns):
    values = _validate_returns(returns)
    equity = 1.0

    for value in values:
        equity *= 1.0 + value

    return equity - 1.0


def annualized_return(returns, periods_per_year=252):
    values = _validate_returns(returns)
    growth = 1.0 + total_return(values)

    if growth < 0:
        return None

    if growth == 0:
        return -1.0

    return growth ** (periods_per_year / len(values)) - 1.0


def max_drawdown(returns):
    values = _validate_returns(returns)
    equity = 1.0
    peak = 1.0
    worst = 0.0
    peak_index = 0
    worst_peak_index = 0
    worst_trough_index = 0

    for index, value in enumerate(values, start=1):
        equity *= 1.0 + value

        if equity > peak:
            peak = equity
            peak_index = index

        drawdown = equity / peak - 1.0 if peak else 0.0

        if drawdown < worst:
            worst = drawdown
            worst_peak_index = peak_index
            worst_trough_index = index

    return {
        "max_drawdown": worst,
        "peak_index": worst_peak_index,
        "trough_index": worst_trough_index,
    }


def turnover_metrics(turnover_series, periods_per_year=252):
    if not isinstance(turnover_series, (list, tuple)) or not turnover_series:
        raise ValueError("Turnover series must be a non-empty list.")

    values = []

    for value in turnover_series:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Turnover values must be numeric.")
        if not math.isfinite(value) or value < 0:
            raise ValueError("Turnover values must be finite and >= 0.")
        values.append(float(value))

    average = mean(values)

    return {
        "mean_turnover": average,
        "annualized_turnover": average * periods_per_year,
        "observation_count": len(values),
    }


def fitness_score(
    sharpe,
    annual_return_value,
    turnover,
    turnover_floor=0.125,
):
    if sharpe is None or annual_return_value is None or turnover is None:
        return None

    denominator = max(abs(turnover), turnover_floor)

    if denominator == 0:
        return None

    return sharpe * math.sqrt(abs(annual_return_value) / denominator)


def correlation(series_a, series_b):
    first = _validate_returns(series_a)
    second = _validate_returns(series_b)

    if len(first) != len(second):
        raise ValueError("Correlation series must have equal length.")

    if len(first) < 2:
        return None

    first_mean = mean(first)
    second_mean = mean(second)
    numerator = sum(
        (a - first_mean) * (b - second_mean)
        for a, b in zip(first, second)
    )
    first_var = sum((a - first_mean) ** 2 for a in first)
    second_var = sum((b - second_mean) ** 2 for b in second)

    if first_var == 0 or second_var == 0:
        return None

    return numerator / math.sqrt(first_var * second_var)


def self_correlation(returns, existing_alpha_returns):
    return correlation(returns, existing_alpha_returns)


def production_correlation(returns, production_alpha_returns):
    return correlation(returns, production_alpha_returns)


def group_performance(returns_by_group, periods_per_year=252):
    """Compute performance metrics per supplied group/sub-universe/region."""
    if not isinstance(returns_by_group, dict):
        raise ValueError("returns_by_group must be a dictionary.")

    results = {}

    for group, returns in returns_by_group.items():
        if not returns:
            results[group] = {"observation_count": 0}
            continue

        values = _validate_returns(returns)
        results[group] = {
            "observation_count": len(values),
            "sharpe": sharpe_ratio(values, periods_per_year),
            "annualized_return": annualized_return(
                values, periods_per_year
            ),
            "max_drawdown": max_drawdown(values)["max_drawdown"],
        }

    return results


def robustness_summary(values):
    """Summarize sensitivity across supplied metric values only."""
    numbers = []

    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Robustness values must be numeric.")
        if not math.isfinite(value):
            raise ValueError("Robustness values must be finite.")
        numbers.append(float(value))

    if not numbers:
        return {
            "count": 0,
            "mean": None,
            "std": None,
            "min": None,
            "max": None,
            "positive_fraction": None,
        }

    return {
        "count": len(numbers),
        "mean": mean(numbers),
        "std": pstdev(numbers) if len(numbers) > 1 else 0.0,
        "min": min(numbers),
        "max": max(numbers),
        "positive_fraction": sum(
            1 for value in numbers if value > 0
        ) / len(numbers),
    }


def parameter_sensitivity(parameter_results, metric="sharpe"):
    """Summarize how one metric varies across parameter settings.

    ``parameter_results`` maps parameter label -> metric dict or numeric
    value. Missing metric values are ignored, never fabricated.
    """
    if not isinstance(parameter_results, dict):
        raise ValueError("parameter_results must be a dictionary.")

    per_parameter = {}
    extracted = []

    for label, value in parameter_results.items():
        if isinstance(value, dict):
            metric_value = value.get(metric)
        else:
            metric_value = value

        if metric_value is None:
            per_parameter[str(label)] = None
            continue

        per_parameter[str(label)] = metric_value
        extracted.append(metric_value)

    return {
        "metric": metric,
        "parameters": per_parameter,
        "summary": robustness_summary(extracted),
    }


SIMULATION_METRIC_KEYS = (
    "sharpe",
    "fitness",
    "returns",
    "turnover",
    "drawdown",
    "margin",
    "long_count",
    "short_count",
    "checks",
)

SIMULATION_KEY_ALIASES = {
    "longCount": "long_count",
    "shortCount": "short_count",
}


def extract_simulation_metrics(raw_result):
    """Extract known metrics from a supplied result; never manufactures them."""
    if raw_result is None:
        return None

    if not isinstance(raw_result, dict):
        raise ValueError("Simulation result must be a dictionary.")

    extracted = {}
    missing = []

    for key in SIMULATION_METRIC_KEYS:
        source_key = None

        if key in raw_result:
            source_key = key
        else:
            for alias, target in SIMULATION_KEY_ALIASES.items():
                if target == key and alias in raw_result:
                    source_key = alias
                    break

        if source_key is None:
            missing.append(key)
        else:
            extracted[key] = raw_result[source_key]

    return {
        "metrics": extracted,
        "missing_metrics": missing,
        "source": "supplied_simulation_result",
        "metric_semantics": METRIC_SEMANTICS,
    }


def analyze_simulation_series(
    returns,
    turnover_series=None,
    periods_per_year=252,
):
    """Compute performance metrics from an explicitly supplied series."""
    values = _validate_returns(returns)
    sharpe = sharpe_ratio(values, periods_per_year)
    annual = annualized_return(values, periods_per_year)
    drawdown = max_drawdown(values)
    turnover = None

    if turnover_series is not None:
        turnover = turnover_metrics(
            turnover_series, periods_per_year
        )

    fitness = None

    if turnover is not None:
        fitness = fitness_score(
            sharpe, annual, turnover["mean_turnover"]
        )

    return {
        "metric_semantics": METRIC_SEMANTICS,
        "observation_count": len(values),
        "sharpe": sharpe,
        "annualized_return": annual,
        "total_return": total_return(values),
        "max_drawdown": drawdown["max_drawdown"],
        "drawdown_peak_index": drawdown["peak_index"],
        "drawdown_trough_index": drawdown["trough_index"],
        "turnover": turnover,
        "fitness": fitness,
        "formulas": dict(FORMULAS),
        "note": (
            "Computed only from the supplied return/turnover series. "
            "No fabricated simulation results are included."
        ),
    }


def summarize_by_dimension(records, dimension, metrics=("sharpe", "fitness")):
    """Group supplied result records by a dimension with no imputation.

    Missing or non-numeric metrics are excluded from averages and reported as
    unavailable for that group. No values are fabricated.
    """
    if not isinstance(records, list):
        raise ValueError("records must be a list.")
    groups = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        key = record.get(dimension)
        key = "unknown" if key in (None, "") else str(key)
        bucket = groups.setdefault(key, {
            "count": 0,
            "classification_counts": {},
            "metric_values": {metric: [] for metric in metrics},
            "missing_metric_counts": {},
        })
        bucket["count"] += 1
        classification = str(record.get("classification") or "UNKNOWN")
        bucket["classification_counts"][classification] = (
            bucket["classification_counts"].get(classification, 0) + 1
        )
        record_metrics = record.get("metrics")
        if isinstance(record_metrics, dict):
            for metric in metrics:
                value = record_metrics.get(metric)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    if math.isfinite(float(value)):
                        bucket["metric_values"][metric].append(float(value))
        for missing in record.get("missing_metrics") or []:
            bucket["missing_metric_counts"][missing] = (
                bucket["missing_metric_counts"].get(missing, 0) + 1
            )
    result = {}
    for key, bucket in sorted(groups.items()):
        metric_summary = {}
        for metric, values in bucket["metric_values"].items():
            metric_summary[metric] = {
                "count": len(values),
                "mean": (sum(values) / len(values)) if values else None,
                "min": min(values) if values else None,
                "max": max(values) if values else None,
            }
        result[key] = {
            "count": bucket["count"],
            "classification_counts": dict(
                sorted(bucket["classification_counts"].items())
            ),
            "metrics": metric_summary,
            "missing_metric_counts": dict(
                sorted(bucket["missing_metric_counts"].items())
            ),
        }
    return result
