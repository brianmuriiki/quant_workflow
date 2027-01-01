"""Strict BRAIN submission-readiness evaluator.

Distinguishes five honest evidence states:
1. ``SIMULATED`` — simulation completed without qualifying metrics yet.
2. ``PERFORMANCE_QUALIFIED`` — Sharpe > target (2.2), Fitness > target (1.0),
   2 or 3 distinct verified fields, <= 8 BRAIN operators, unique fingerprint.
3. ``BRAIN_CHECKS_PASSED`` — all returned IS checks passed (0 FAIL checks).
4. ``SUBMISSION_ELIGIBLE`` — PERFORMANCE_QUALIFIED + BRAIN_CHECKS_PASSED +
   no pending required checks + self/prod correlation available & present.
5. ``SUBMITTED`` — explicitly marked submitted externally (never automated).

Never falsely marks a candidate submission-eligible while any required check
remains failed or unknown/pending.
"""

from __future__ import annotations

import json
import math
from typing import Any

from brain_research.expression_intelligence.validator import validate_expression
from brain_research.simulation.queue import field_supports_config

READINESS_STATES = (
    "NOT_SIMULATED",
    "SIMULATED",
    "PERFORMANCE_QUALIFIED",
    "BRAIN_CHECKS_PASSED",
    "SUBMISSION_ELIGIBLE",
    "SUBMITTED",
)

TERMINAL_SUCCESS = {"COMPLETE", "WARNING"}


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    fval = float(value)
    return fval if math.isfinite(fval) else None


def _extract_checks(result: dict) -> tuple[list[dict], list[str], list[str]]:
    raw_alpha = result.get("raw_alpha")
    if not isinstance(raw_alpha, dict):
        raw_text = result.get("raw_alpha_json")
        raw_alpha = json.loads(raw_text) if isinstance(raw_text, str) and raw_text else {}
    is_block = raw_alpha.get("is") if isinstance(raw_alpha, dict) else {}
    checks = is_block.get("checks") if isinstance(is_block, dict) else []
    if not isinstance(checks, list):
        checks = []
    cleaned = []
    failed = []
    pending = []
    for chk in checks:
        if not isinstance(chk, dict):
            continue
        name = str(chk.get("name") or "UNKNOWN")
        outcome = str(chk.get("result") or "").upper()
        cleaned.append({"name": name, "result": outcome or None, "value": chk.get("value"), "limit": chk.get("limit")})
        if outcome == "FAIL":
            failed.append(name)
        elif outcome == "PENDING":
            pending.append(name)
    return cleaned, failed, pending


def evaluate_submission_readiness(
    result: dict | None,
    expression: str,
    settings: dict,
    field_catalogue: dict,
    operator_index: Any,
    *,
    target_sharpe: float = 2.2,
    target_fitness: float = 1.0,
    max_operators: int = 8,
    already_submitted: bool = False,
) -> dict[str, Any]:
    """Evaluate strict readiness state and retain full factual evidence."""
    validation = validate_expression(
        expression,
        field_catalogue,
        operator_index,
        field_count_rule="2_or_3",
        max_operators=max_operators,
    )
    reasons: list[str] = list(validation["rejection_reason"].split("; ")) if validation["rejection_reason"] else []

    fields_by_id = {
        str(f["id"]): f
        for f in (field_catalogue or {}).get("fields", [])
        if isinstance(f, dict) and f.get("id")
    }
    for fid in validation["fields"]:
        field = fields_by_id.get(fid)
        if not field or not field_supports_config(field, settings, verified_only=True):
            reasons.append(
                f"Field {fid!r} lacks verified compatibility for "
                f"{settings.get('region')} {settings.get('universe')} D{settings.get('delay')}."
            )

    if not isinstance(result, dict):
        return {
            "state": "NOT_SIMULATED",
            "submission_eligible": False,
            "performance_qualified": False,
            "brain_checks_passed": False,
            "operator_count": validation["operator_count"],
            "distinct_field_count": validation["distinct_field_count"],
            "failed_checks": [],
            "pending_checks": [],
            "checks": [],
            "reasons": reasons or ["No completed simulation result."],
        }

    sim_status = str(result.get("simulation_status") or "").upper()
    metrics = result.get("metrics") or {}
    if isinstance(result.get("metrics_json"), str) and not metrics:
        metrics = json.loads(result["metrics_json"] or "{}")

    sharpe = _num(metrics.get("sharpe"))
    fitness = _num(metrics.get("fitness"))
    self_corr = _num(metrics.get("self_correlation"))
    prod_corr = _num(metrics.get("production_correlation"))
    checks, failed_checks, pending_checks = _extract_checks(result)

    if sim_status not in TERMINAL_SUCCESS:
        reasons.append(f"Simulation status is {sim_status!r}, not completed success.")
    if not result.get("simulation_id"):
        reasons.append("Simulation ID is missing.")
    if sharpe is None:
        reasons.append("Sharpe is missing.")
    elif not sharpe > target_sharpe:
        reasons.append(f"Sharpe {sharpe} <= {target_sharpe}.")
    if fitness is None:
        reasons.append("Fitness is missing.")
    elif not fitness > target_fitness:
        reasons.append(f"Fitness {fitness} <= {target_fitness}.")

    perf_qualified = (
        validation["valid"]
        and sim_status in TERMINAL_SUCCESS
        and bool(result.get("simulation_id"))
        and sharpe is not None
        and fitness is not None
        and sharpe > target_sharpe
        and fitness > target_fitness
        and not any("lacks verified compatibility" in r for r in reasons)
    )
    checks_passed = bool(checks) and len(failed_checks) == 0 and len(pending_checks) == 0

    if self_corr is None:
        reasons.append("self_correlation is missing/pending.")
    if prod_corr is None:
        reasons.append("production_correlation is missing/pending.")
    if failed_checks:
        reasons.append(f"Failed platform checks: {failed_checks}.")
    if pending_checks:
        reasons.append(f"Pending platform checks: {pending_checks}.")

    eligible = bool(
        perf_qualified
        and checks_passed
        and len(pending_checks) == 0
        and self_corr is not None
        and prod_corr is not None
    )

    if already_submitted and eligible:
        state = "SUBMITTED"
    elif eligible:
        state = "SUBMISSION_ELIGIBLE"
    elif checks_passed and perf_qualified:
        state = "BRAIN_CHECKS_PASSED"
    elif perf_qualified:
        state = "PERFORMANCE_QUALIFIED"
    else:
        state = "SIMULATED"

    return {
        "state": state,
        "submission_eligible": eligible,
        "performance_qualified": perf_qualified,
        "brain_checks_passed": checks_passed,
        "sharpe": sharpe,
        "fitness": fitness,
        "self_correlation": self_corr,
        "production_correlation": prod_corr,
        "operator_count": validation["operator_count"],
        "distinct_field_count": validation["distinct_field_count"],
        "failed_checks": failed_checks,
        "pending_checks": pending_checks,
        "checks": checks,
        "reasons": reasons,
    }
