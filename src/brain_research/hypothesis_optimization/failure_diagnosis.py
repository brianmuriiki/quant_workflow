"""Evidence-based failure diagnosis across categories A through E.

Never invents a reason: every diagnosis cites the exact validation error,
simulation error message, or platform check returned by BRAIN.
"""

from __future__ import annotations

from typing import Any


CATEGORY_EXPRESSION_SYNTAX = "expression_syntax"
CATEGORY_DATA = "data"
CATEGORY_CONFIG = "simulation_config"
CATEGORY_PERFORMANCE = "performance"
CATEGORY_ELIGIBILITY = "platform_eligibility"


def _classify_validation_error(err: dict[str, Any]) -> tuple[str, str, bool]:
    code = str(err.get("code") or "").lower()
    if code in ("syntax_error", "empty_expression", "unknown_operator", "unsupported_operator",
                "wrong_argument_count", "unknown_named_argument", "duplicate_named_argument",
                "operator_limit_exceeded"):
        return CATEGORY_EXPRESSION_SYNTAX, code, True
    if code in ("unknown_field", "missing_required_field", "incompatible_field",
                "field_compatibility_not_verified", "insufficient_distinct_fields",
                "too_many_distinct_fields"):
        repairable = code not in ("incompatible_field", "field_compatibility_not_verified")
        return CATEGORY_DATA, code, repairable
    if code in ("unverified_configuration", "invalid_simulation_payload"):
        return CATEGORY_CONFIG, code, True
    return CATEGORY_EXPRESSION_SYNTAX, code or "validation_error", False


def diagnose_validation_errors(validation_errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Diagnose local AST or queue validation errors honestly."""
    diagnoses = []
    for err in validation_errors or []:
        category, subcategory, repairable = _classify_validation_error(err)
        diagnoses.append({
            "category": category,
            "subcategory": subcategory,
            "severity": "error",
            "repairable": repairable,
            "original_message": str(err.get("message") or ""),
            "evidence": dict(err),
        })
    return diagnoses


def diagnose_simulation_result(
    result: dict[str, Any] | None,
    *,
    target_sharpe: float = 2.2,
    target_fitness: float = 1.0,
    turnover_max: float = 0.35,
) -> list[dict[str, Any]]:
    """Diagnose performance & platform-check failures from an actual result."""
    if not isinstance(result, dict):
        return [{
            "category": CATEGORY_CONFIG,
            "subcategory": "missing_result",
            "severity": "error",
            "repairable": False,
            "original_message": "No simulation result record available.",
            "evidence": {},
        }]

    diagnoses: list[dict[str, Any]] = []
    sim_status = str(result.get("simulation_status") or "").upper()
    err_msg = result.get("error_message")

    if sim_status in ("ERROR", "FAIL", "CANCELLED", "TIMEOUT") or err_msg:
        msg = str(err_msg or f"Simulation ended with status {sim_status}.")
        low = msg.lower()
        if any(tok in low for tok in ("operator", "syntax", "parse", "argument", "type")):
            cat, sub, rep = CATEGORY_EXPRESSION_SYNTAX, "api_expression_error", True
        elif any(tok in low for tok in ("field", "dataset", "unknown identifier", "coverage")):
            cat, sub, rep = CATEGORY_DATA, "api_data_error", True
        elif any(tok in low for tok in ("universe", "delay", "neutralization", "setting", "region")):
            cat, sub, rep = CATEGORY_CONFIG, "api_config_error", True
        else:
            cat, sub, rep = CATEGORY_PERFORMANCE, f"terminal_{sim_status.lower() or 'error'}", False
        diagnoses.append({
            "category": cat,
            "subcategory": sub,
            "severity": "error",
            "repairable": rep,
            "original_message": msg,
            "evidence": {"simulation_status": sim_status},
        })

    metrics = result.get("metrics") or {}
    sharpe = metrics.get("sharpe")
    fitness = metrics.get("fitness")
    turnover = metrics.get("turnover")
    returns = metrics.get("returns")

    if isinstance(sharpe, (int, float)) and sharpe <= target_sharpe:
        diagnoses.append({
            "category": CATEGORY_PERFORMANCE,
            "subcategory": "low_sharpe",
            "severity": "warning" if sharpe > 0 else "error",
            "repairable": sharpe > -0.5,
            "original_message": f"Sharpe {sharpe} does not exceed target {target_sharpe}.",
            "evidence": {"sharpe": sharpe, "target_sharpe": target_sharpe},
        })
    if isinstance(fitness, (int, float)) and fitness <= target_fitness:
        diagnoses.append({
            "category": CATEGORY_PERFORMANCE,
            "subcategory": "low_fitness",
            "severity": "warning" if fitness > 0.4 else "error",
            "repairable": True,
            "original_message": f"Fitness {fitness} does not exceed target {target_fitness}.",
            "evidence": {"fitness": fitness, "target_fitness": target_fitness, "turnover": turnover},
        })
    if isinstance(turnover, (int, float)) and turnover > turnover_max:
        diagnoses.append({
            "category": CATEGORY_PERFORMANCE,
            "subcategory": "high_turnover",
            "severity": "warning",
            "repairable": True,
            "original_message": f"Turnover {turnover} exceeds soft research ceiling {turnover_max}.",
            "evidence": {"turnover": turnover, "turnover_max": turnover_max},
        })
    if isinstance(returns, (int, float)) and returns <= 0:
        diagnoses.append({
            "category": CATEGORY_PERFORMANCE,
            "subcategory": "poor_returns",
            "severity": "error",
            "repairable": False,
            "original_message": f"Returns {returns} are non-positive.",
            "evidence": {"returns": returns},
        })

    raw_alpha = result.get("raw_alpha") or {}
    checks = ((raw_alpha.get("is") or {}).get("checks") or []) if isinstance(raw_alpha, dict) else []
    for check in checks:
        if not isinstance(check, dict):
            continue
        outcome = str(check.get("result") or "").upper()
        if outcome != "FAIL":
            continue
        name = str(check.get("name") or "UNKNOWN").upper()
        if name in ("LOW_SHARPE", "LOW_FITNESS", "LOW_TURNOVER", "HIGH_TURNOVER"):
            sub = name.lower()
            cat = CATEGORY_PERFORMANCE
            rep = True
        elif name in ("SELF_CORRELATION", "PROD_CORRELATION", "PRODUCTION_CORRELATION"):
            sub = "high_correlation"
            cat = CATEGORY_PERFORMANCE
            rep = True
        elif name == "CONCENTRATED_WEIGHT":
            sub = "concentrated_weight"
            cat = CATEGORY_ELIGIBILITY
            rep = True
        elif name == "LOW_SUB_UNIVERSE_SHARPE":
            sub = "low_sub_universe_sharpe"
            cat = CATEGORY_ELIGIBILITY
            rep = True
        elif "ROBUST" in name or "JPN" in name or "LADDER" in name or "CLUSTER" in name:
            sub = name.lower()
            cat = CATEGORY_ELIGIBILITY
            rep = True
        else:
            sub = name.lower()
            cat = CATEGORY_ELIGIBILITY
            rep = False
        diagnoses.append({
            "category": cat,
            "subcategory": sub,
            "severity": "error",
            "repairable": rep,
            "original_message": (
                f"Platform check {name} returned FAIL "
                f"(value={check.get('value')}, limit={check.get('limit')})."
            ),
            "evidence": dict(check),
        })

    return diagnoses
