"""Strict alpha qualification against completed simulation evidence.

Qualification is intentionally separate from the aspirational research
filters used for result classification. Only actual completed BRAIN results
with supplied Sharpe and Fitness metrics can qualify; missing metrics are
never imputed.
"""

from __future__ import annotations

import json
import math

from brain_research.ledger import get_experiment
from brain_research.simulation.queue import get_job
from brain_research.simulation.results import (
    PRODUCTION_CORRELATION_CHECK_NAMES,
    SELF_CORRELATION_CHECK_NAMES,
    extract_alpha_metrics,
    list_simulation_results,
)

TERMINAL_SUCCESS_STATUSES = {"COMPLETE", "WARNING"}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value):
        return None
    return value


def _result_metrics(result):
    """Return stored metrics plus correlations from later checks."""
    metrics = _stored_metrics(result)
    checks = result.get("submission_checks")
    if not checks:
        return metrics
    later = extract_alpha_metrics({"is": {"checks": checks}})["metrics"]
    return {
        **metrics,
        **{key: value for key, value in later.items() if value is not None},
    }


def _stored_metrics(result):
    metrics = result.get("metrics")
    if isinstance(metrics, dict):
        return metrics
    raw = result.get("metrics_json")
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _experiment_field_ids(experiment):
    if not isinstance(experiment, dict):
        return []
    field_ids = experiment.get("field_ids")
    if isinstance(field_ids, list):
        return [str(item) for item in field_ids if item]
    raw = experiment.get("field_ids_json")
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if isinstance(parsed, list):
            return [str(item) for item in parsed if item]
    return []


def unresolved_correlation_checks(checks):
    """Return correlation checks that BRAIN has not decided yet.

    Self-correlation must be present. Production correlation counts only when
    BRAIN lists it for the alpha.
    """
    outcomes = {
        str(item.get("name") or "").upper(): str(
            item.get("result") or ""
        ).upper()
        for item in checks
        if isinstance(item, dict)
    }
    names = SELF_CORRELATION_CHECK_NAMES | (
        PRODUCTION_CORRELATION_CHECK_NAMES & outcomes.keys()
    )
    return sorted(
        name for name in names
        if outcomes.get(name) not in ("PASS", "WARNING", "FAIL")
    )


def _raw_alpha(result):
    raw_alpha = result.get("raw_alpha")
    if not isinstance(raw_alpha, dict):
        raw_text = result.get("raw_alpha_json")
        if isinstance(raw_text, str) and raw_text:
            try:
                parsed = json.loads(raw_text)
                raw_alpha = parsed if isinstance(parsed, dict) else {}
            except (TypeError, ValueError):
                raw_alpha = {}
        else:
            raw_alpha = {}
    return raw_alpha


def _out_of_sample_sharpe(result):
    """Return BRAIN's Sharpe for the held-out test period, if reported."""
    test_block = _raw_alpha(result).get("test")
    if not isinstance(test_block, dict):
        return None
    return _number(test_block.get("sharpe"))


def _merged_checks(result):
    """Return the alpha's checks, preferring ones requested after simulation."""
    is_block = _raw_alpha(result).get("is")
    checks = is_block.get("checks") if isinstance(is_block, dict) else []
    if not isinstance(checks, list):
        checks = []
    later = result.get("submission_checks") or []
    replaced = {item.get("name") for item in later if isinstance(item, dict)}
    return [
        item for item in checks
        if isinstance(item, dict) and item.get("name") not in replaced
    ] + later


def with_submission_checks(result):
    """Return a copy whose metrics and checks include later submission checks."""
    raw_alpha = _raw_alpha(result)
    is_block = raw_alpha.get("is")
    return {
        **result,
        "metrics": _result_metrics(result),
        "raw_alpha": {
            **raw_alpha,
            "is": {
                **(is_block if isinstance(is_block, dict) else {}),
                "checks": _merged_checks(result),
            },
        },
    }


def _extract_platform_checks(result):
    """Sort platform checks into all, failed and pending."""
    checks = _merged_checks(result)
    cleaned = []
    failed = []
    pending = []
    for item in checks:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        outcome = str(item.get("result") or "").strip().upper()
        entry = {
            "name": name,
            "result": outcome or None,
            "value": item.get("value"),
            "limit": item.get("limit"),
        }
        cleaned.append(entry)
        if outcome == "FAIL":
            failed.append(name or "UNKNOWN")
        elif outcome == "PENDING":
            pending.append(name or "UNKNOWN")
    return cleaned, failed, pending


def evaluate_result_qualification(result, policy, experiment=None):
    """Evaluate one stored result against strict qualification conditions."""
    reasons = []
    if not isinstance(result, dict):
        return {
            "qualifies": False,
            "reasons": ["No stored simulation result."],
            "sharpe": None,
            "fitness": None,
        }

    status = str(result.get("simulation_status") or "").upper()
    if status not in TERMINAL_SUCCESS_STATUSES:
        reasons.append(
            f"Simulation status is {result.get('simulation_status')!r}, "
            "not a completed success status."
        )
    if result.get("error_message"):
        reasons.append("Simulation result has an error message.")

    metrics = _result_metrics(result)
    sharpe = _number(metrics.get("sharpe"))
    fitness = _number(metrics.get("fitness"))
    target_sharpe = float(policy.target_sharpe)
    target_fitness = float(policy.target_fitness)
    allowed_counts = set(
        int(item) for item in getattr(
            policy, "allowed_distinct_field_counts", (2, 3)
        )
    )

    if sharpe is None:
        reasons.append("Sharpe is missing.")
    elif not sharpe > target_sharpe:
        reasons.append(
            f"Sharpe {sharpe} does not exceed {target_sharpe}."
        )
    if fitness is None:
        reasons.append("Fitness is missing.")
    elif not fitness > target_fitness:
        reasons.append(
            f"Fitness {fitness} does not exceed {target_fitness}."
        )

    simulation_id = result.get("simulation_id")
    if not simulation_id:
        reasons.append("Simulation ID is missing.")

    if experiment is not None:
        validation_status = experiment.get("validation_status")
        if validation_status != "valid":
            reasons.append(
                f"Experiment validation_status is {validation_status!r}."
            )
        field_ids = list(dict.fromkeys(_experiment_field_ids(experiment)))
        if len(field_ids) not in allowed_counts:
            reasons.append(
                f"Distinct field count {len(field_ids)} is not in "
                f"{sorted(allowed_counts)}."
            )
    else:
        reasons.append("Associated experiment record is missing.")

    platform_checks, failed_checks, pending_checks = _extract_platform_checks(result)
    if failed_checks:
        reasons.append("Failed platform checks: " + ", ".join(failed_checks) + ".")
    self_corr = _number(metrics.get("self_correlation"))
    prod_corr = _number(metrics.get("production_correlation"))
    test_sharpe = _out_of_sample_sharpe(result)
    if policy.require_correlation_checks:
        unresolved = unresolved_correlation_checks(platform_checks)
        if unresolved:
            reasons.append(
                "Correlation checks not completed: "
                + ", ".join(unresolved) + "."
            )
    if policy.test_period:
        if test_sharpe is None:
            reasons.append("Out-of-sample Sharpe is missing.")
        elif not test_sharpe > policy.min_test_sharpe:
            reasons.append(
                f"Out-of-sample Sharpe {test_sharpe} does not exceed "
                f"{policy.min_test_sharpe}."
            )
    platform_submitable = bool(
        len(reasons) == 0
        and len(pending_checks) == 0
        and self_corr is not None
        and prod_corr is not None
        and bool(platform_checks)
    )

    return {
        "qualifies": len(reasons) == 0,
        "reasons": reasons,
        "sharpe": sharpe,
        "fitness": fitness,
        "test_sharpe": test_sharpe,
        "target_sharpe": target_sharpe,
        "target_fitness": target_fitness,
        "allowed_distinct_field_counts": sorted(allowed_counts),
        "simulation_id": result.get("simulation_id"),
        "alpha_id": result.get("alpha_id"),
        "platform_checks": platform_checks,
        "failed_platform_checks": failed_checks,
        "pending_platform_checks": pending_checks,
        "platform_submitable": platform_submitable,
    }


def qualifying_alphas(conn, policy):
    """Return unique qualifying alpha records from actual stored results.

    A candidate is counted once; duplicate expression fingerprints are
    excluded after the first qualifying occurrence.
    """
    results = list_simulation_results(conn)
    results.sort(key=lambda item: (item.get("id") or 0))
    seen_fingerprints = set()
    qualifying = []
    rejected = []

    for result in results:
        experiment = get_experiment(conn, result.get("experiment_id"))
        evaluation = evaluate_result_qualification(
            result, policy, experiment
        )
        fingerprint = None
        if isinstance(experiment, dict):
            fingerprint = (
                experiment.get("expression_fingerprint")
                or experiment.get("fingerprint")
            )
        if evaluation["qualifies"]:
            if fingerprint and fingerprint in seen_fingerprints:
                evaluation["qualifies"] = False
                evaluation["reasons"].append(
                    "Duplicate expression fingerprint already qualified."
                )
            else:
                if fingerprint:
                    seen_fingerprints.add(fingerprint)
                job = get_job(conn, result.get("job_id"))
                qualifying.append({
                    "result_id": result.get("id"),
                    "job_id": result.get("job_id"),
                    "experiment_id": result.get("experiment_id"),
                    "simulation_id": result.get("simulation_id")
                    or (job or {}).get("simulation_id"),
                    "alpha_id": result.get("alpha_id"),
                    "expression": result.get("expression")
                    or (experiment or {}).get("expression"),
                    "expression_fingerprint": fingerprint,
                    "region": result.get("region"),
                    "universe": result.get("universe"),
                    "delay": result.get("delay"),
                    "decay": result.get("decay"),
                    "neutralization": result.get("neutralization"),
                    "sharpe": evaluation["sharpe"],
                    "fitness": evaluation["fitness"],
                    "test_sharpe": evaluation["test_sharpe"],
                    "metrics": _result_metrics(result),
                    "simulation_status": result.get("simulation_status"),
                    "classification": result.get("classification"),
                    "target_sharpe": evaluation["target_sharpe"],
                    "target_fitness": evaluation["target_fitness"],
                    "platform_checks": evaluation["platform_checks"],
                    "failed_platform_checks": evaluation["failed_platform_checks"],
                    "pending_platform_checks": evaluation["pending_platform_checks"],
                    "platform_submitable": evaluation["platform_submitable"],
                })
                continue
        if not evaluation["qualifies"]:
            rejected.append({
                "result_id": result.get("id"),
                "experiment_id": result.get("experiment_id"),
                "simulation_id": result.get("simulation_id"),
                "alpha_id": result.get("alpha_id"),
                "sharpe": evaluation.get("sharpe"),
                "fitness": evaluation.get("fitness"),
                "reasons": evaluation.get("reasons", []),
            })

    return qualifying


def qualification_progress(conn, policy):
    alphas = qualifying_alphas(conn, policy)
    target = int(policy.max_qualifying_alphas)
    return {
        "qualifying_alphas_found": len(alphas),
        "target": target,
        "remaining": max(0, target - len(alphas)),
        "target_reached": len(alphas) >= target,
        "target_sharpe": float(policy.target_sharpe),
        "target_fitness": float(policy.target_fitness),
        "allowed_distinct_field_counts": list(
            getattr(policy, "allowed_distinct_field_counts", (2, 3))
        ),
        "alphas": alphas,
    }
