"""Simulation result extraction, classification, and immutable storage.

Nothing here fabricates metrics: values are recorded only when supplied by
the BRAIN API response. Missing metrics stay ``None`` and are listed in
``missing_metrics``.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone

from brain_research.simulation.policy import ResearchFilters

METRIC_KEYS = (
    "sharpe",
    "fitness",
    "returns",
    "turnover",
    "drawdown",
)

CORRELATION_KEYS = (
    "self_correlation",
    "production_correlation",
)

ALL_METRIC_KEYS = METRIC_KEYS + CORRELATION_KEYS

RESULT_CLASSIFICATIONS = {
    "SIMULATED",
    "PROMISING",
    "NEEDS_IMPROVEMENT",
    "REJECTED",
    "ERROR",
}

SELF_CORRELATION_CHECK_NAMES = {"SELF_CORRELATION"}
PRODUCTION_CORRELATION_CHECK_NAMES = {
    "PROD_CORRELATION",
    "PRODUCTION_CORRELATION",
}


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value):
        return None
    return value


def _clean_checks(checks):
    cleaned = []
    if not isinstance(checks, list):
        return cleaned

    for check in checks:
        if not isinstance(check, dict):
            continue
        cleaned.append({
            key: check.get(key)
            for key in ("name", "result", "value", "limit")
            if key in check
        })
    return cleaned


def extract_alpha_metrics(alpha_body):
    """Extract documented ``is`` metrics and correlation checks.

    Missing or non-numeric values are reported as missing, never imputed.
    """
    metrics = {key: None for key in ALL_METRIC_KEYS}
    checks = []

    if isinstance(alpha_body, dict):
        is_block = alpha_body.get("is")
        if isinstance(is_block, dict):
            for key in METRIC_KEYS:
                metrics[key] = _number(is_block.get(key))

            checks = _clean_checks(is_block.get("checks"))

            for check in checks:
                name = str(check.get("name") or "").upper()
                value = _number(check.get("value"))
                if value is None:
                    continue
                if name in SELF_CORRELATION_CHECK_NAMES:
                    metrics["self_correlation"] = value
                elif name in PRODUCTION_CORRELATION_CHECK_NAMES:
                    metrics["production_correlation"] = value

    available = [
        key for key in ALL_METRIC_KEYS if metrics.get(key) is not None
    ]
    missing = [
        key for key in ALL_METRIC_KEYS if metrics.get(key) is None
    ]
    return {
        "metrics": metrics,
        "available_metrics": available,
        "missing_metrics": missing,
        "checks": checks,
    }


def _filter_value(filters, key, default):
    if filters is None:
        return default
    if isinstance(filters, dict):
        return filters.get(key, default)
    return getattr(filters, key, default)


def evaluate_performance(metrics, filters=None):
    """Evaluate available metrics against research targets.

    Targets are aspirational research filters, not platform submission
    rules. Unavailable metrics are ignored for pass/fail purposes and listed
    in ``unavailable_metrics``.
    """
    metrics = metrics or {}
    sharpe_min = _filter_value(filters, "sharpe_min", 3.0)
    fitness_min = _filter_value(filters, "fitness_min", 2.0)
    turnover_min = _filter_value(filters, "turnover_min", 0.02)
    turnover_max = _filter_value(filters, "turnover_max", 0.35)
    self_corr_max = _filter_value(
        filters, "self_correlation_max", 0.70
    )
    prod_corr_max = _filter_value(
        filters, "production_correlation_max", 0.65
    )

    target_results = {}
    failures = []
    passes = []
    unavailable = []

    def apply(name, value, predicate, description):
        if value is None:
            unavailable.append(name)
            target_results[name] = {
                "status": "unavailable",
                "value": None,
                "target": description,
            }
            return
        passed = bool(predicate(value))
        target_results[name] = {
            "status": "pass" if passed else "fail",
            "value": value,
            "target": description,
        }
        if passed:
            passes.append(name)
        else:
            failures.append(name)

    apply(
        "sharpe",
        metrics.get("sharpe"),
        lambda value: value > sharpe_min,
        f"> {sharpe_min}",
    )
    apply(
        "fitness",
        metrics.get("fitness"),
        lambda value: value > fitness_min,
        f"> {fitness_min}",
    )
    apply(
        "turnover",
        metrics.get("turnover"),
        lambda value: turnover_min <= value <= turnover_max,
        f"{turnover_min} to {turnover_max}",
    )
    apply(
        "self_correlation",
        metrics.get("self_correlation"),
        lambda value: value < self_corr_max,
        f"< {self_corr_max}",
    )
    apply(
        "production_correlation",
        metrics.get("production_correlation"),
        lambda value: value < prod_corr_max,
        f"< {prod_corr_max}",
    )

    if (
        metrics.get("sharpe") is not None
        and metrics.get("sharpe") <= 0
    ):
        classification = "REJECTED"
    elif failures:
        classification = "NEEDS_IMPROVEMENT"
    elif (
        metrics.get("sharpe") is not None
        and metrics.get("fitness") is not None
    ):
        classification = "PROMISING"
    else:
        classification = "SIMULATED"

    return {
        "classification": classification,
        "target_results": target_results,
        "passed_targets": passes,
        "failed_targets": failures,
        "unavailable_metrics": unavailable,
    }


def classify_metrics(metrics, filters=None, error=None):
    if error:
        return "ERROR"
    return evaluate_performance(metrics, filters)["classification"]


def simulation_error_message(simulation_status, simulation_body=None):
    """Return a factual error description for terminal failure statuses."""
    status = (
        simulation_status or ""
    ).upper() if simulation_status else ""

    if status in ("COMPLETE", "WARNING"):
        return None

    body = simulation_body if isinstance(simulation_body, dict) else {}
    message = body.get("message")
    location = body.get("location")

    parts = []
    if status:
        parts.append(f"simulation status {status}")
    if isinstance(message, str) and message.strip():
        parts.append(message.strip())
    if isinstance(location, dict):
        location_bits = []
        for key in ("property", "line", "start", "end"):
            if key in location and location[key] is not None:
                location_bits.append(f"{key}={location[key]}")
        if location_bits:
            parts.append("code location " + ", ".join(location_bits))

    if not parts:
        return "Simulation ended without a usable alpha."
    return "; ".join(parts)


def _result_row_to_dict(row):
    if row is None:
        return None

    item = dict(row)
    for source, target, fallback in (
        ("metrics_json", "metrics", {}),
        ("available_metrics_json", "available_metrics", []),
        ("missing_metrics_json", "missing_metrics", []),
        ("raw_simulation_json", "raw_simulation", None),
        ("raw_alpha_json", "raw_alpha", None),
        ("response_metadata_json", "response_metadata", {}),
    ):
        if source in item:
            raw = item.get(source)
            try:
                item[target] = json.loads(raw) if raw else fallback
            except (TypeError, ValueError):
                item[target] = fallback
    return item


def get_result_for_job(conn, job_id):
    row = conn.execute(
        "SELECT * FROM simulation_results WHERE job_id = ?",
        (job_id,),
    ).fetchone()
    return _result_row_to_dict(row)


def list_simulation_results(conn, experiment_id=None, classification=None):
    clauses = []
    arguments = []

    if experiment_id is not None:
        clauses.append("experiment_id = ?")
        arguments.append(experiment_id)
    if classification:
        clauses.append("classification = ?")
        arguments.append(classification)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM simulation_results {where} ORDER BY id",
        arguments,
    ).fetchall()
    results = [_result_row_to_dict(row) for row in rows]
    # Checks requested after the simulation. The stored result itself stays
    # immutable, so they are attached rather than merged into it.
    completed = {
        row["alpha_id"]: json.loads(row["checks_json"])
        for row in conn.execute(
            "SELECT alpha_id, checks_json FROM submission_checks "
            "WHERE status = 'completed'"
        )
    }
    for item in results:
        item["submission_checks"] = completed.get(item["alpha_id"])
    return results


def store_simulation_result(
    conn,
    *,
    job_id,
    experiment_id,
    simulation_id,
    alpha_id,
    simulation_status,
    classification,
    expression,
    region,
    universe,
    delay,
    decay,
    neutralization,
    metrics,
    available_metrics,
    missing_metrics,
    self_correlation,
    production_correlation,
    error_message,
    submission_at,
    completion_at,
    raw_simulation,
    raw_alpha,
    response_metadata,
):
    """Store one final result immutably.

    If a result already exists for the job (or simulation id), the existing
    record is returned unchanged. Actual simulation results are never
    overwritten.
    """
    if classification not in RESULT_CLASSIFICATIONS:
        raise ValueError(f"Unsupported classification: {classification}")

    existing = get_result_for_job(conn, job_id)
    if existing is not None:
        return existing

    if simulation_id:
        row = conn.execute(
            "SELECT * FROM simulation_results WHERE simulation_id = ?",
            (simulation_id,),
        ).fetchone()
        if row is not None:
            return _result_row_to_dict(row)

    cursor = conn.execute(
        "INSERT INTO simulation_results ("
        "job_id, experiment_id, simulation_id, alpha_id, "
        "simulation_status, classification, expression, region, universe, "
        "delay, decay, neutralization, metrics_json, "
        "available_metrics_json, missing_metrics_json, self_correlation, "
        "production_correlation, error_message, submission_at, "
        "completion_at, raw_simulation_json, raw_alpha_json, "
        "response_metadata_json, created_at"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
        "?, ?, ?, ?, ?, ?)",
        (
            job_id,
            experiment_id,
            simulation_id,
            alpha_id,
            simulation_status,
            classification,
            expression,
            region,
            universe,
            delay,
            decay,
            neutralization,
            json.dumps(metrics or {}, sort_keys=True),
            json.dumps(available_metrics or [], sort_keys=True),
            json.dumps(missing_metrics or [], sort_keys=True),
            self_correlation,
            production_correlation,
            error_message,
            submission_at,
            completion_at,
            json.dumps(raw_simulation, sort_keys=True) if raw_simulation is not None else None,
            json.dumps(raw_alpha, sort_keys=True) if raw_alpha is not None else None,
            json.dumps(response_metadata or {}, sort_keys=True),
            _utc_now(),
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM simulation_results WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
    return _result_row_to_dict(row)
