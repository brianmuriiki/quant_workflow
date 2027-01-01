"""Targeted automatic repair engine respecting 2/3 fields & <=8 operators.

Every repaired candidate is strictly validated through ``validate_expression``
with ``field_count_rule="2_or_3"`` and ``max_operators=8`` before returning.
Repairs never bypass BRAIN limits or mislabel failed checks as passed.
"""

from __future__ import annotations

import re
from typing import Any

from brain_research.expression_intelligence.validator import (
    ast_operator_sequence,
    validate_expression,
)
from brain_research.hypothesis_optimization.failure_diagnosis import CATEGORY_CONFIG


def _bump_lookbacks(expression: str, factor: float = 2.0, cap: int = 250) -> str:
    """Increase numeric window literals inside ts_* calls conservatively."""
    def _repl(match: re.Match) -> str:
        val = int(match.group(2))
        if val <= 1 or val > 250:
            return match.group(0)
        new_val = min(cap, max(val + 5, int(round(val * factor))))
        return f"{match.group(1)}{new_val}{match.group(3)}"

    return re.sub(r"(,\s*)(\d+)(\s*\))", _repl, expression)


def _shrink_lookbacks(expression: str, factor: float = 0.5, floor: int = 5) -> str:
    def _repl(match: re.Match) -> str:
        val = int(match.group(2))
        if val <= floor or val > 250:
            return match.group(0)
        new_val = max(floor, int(round(val * factor)))
        return f"{match.group(1)}{new_val}{match.group(3)}"

    return re.sub(r"(,\s*)(\d+)(\s*\))", _repl, expression)


def _reduce_operator_count_candidate(fields: list[str], op_names: set[str]) -> str | None:
    """Rebuild a compact <= 8 operator equivalent from the same 2–3 fields."""
    if len(fields) == 2:
        if {"ts_decay_linear", "rank", "ts_zscore"} <= op_names:
            return f"ts_decay_linear(rank(ts_zscore({fields[0]}, 60)) + rank(ts_zscore({fields[1]}, 60)), 10)"
        if "rank" in op_names:
            return f"rank({fields[0]}) + rank({fields[1]})"
    if len(fields) == 3:
        if {"ts_decay_linear", "rank", "ts_zscore"} <= op_names:
            return f"ts_decay_linear(rank({fields[0]}) + rank({fields[1]}) + rank(ts_zscore({fields[2]}, 60)), 10)"
        if "rank" in op_names:
            return f"rank({fields[0]}) + rank({fields[1]}) + rank({fields[2]})"
    return None


def propose_repairs(
    parent_expression: str,
    parent_settings: dict[str, Any],
    diagnoses: list[dict[str, Any]],
    field_catalogue: dict,
    operator_index: Any,
    *,
    required_fields: list[str] | None = None,
    max_operators: int = 8,
    max_repairs: int = 6,
) -> list[dict[str, Any]]:
    """Generate targeted, AST-validated repair candidates for a parent alpha."""
    op_names = set(operator_index.names())
    fields = list(dict.fromkeys(required_fields or []))
    proposals: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, tuple]] = set()

    def _emit(expr: str, settings: dict, category: str, subcategory: str, strategy: str, notes: str):
        if len(proposals) >= max_repairs:
            return
        validation = validate_expression(
            expr,
            field_catalogue,
            operator_index,
            field_count_rule="2_or_3",
            max_operators=max_operators,
        )
        key = (validation["fingerprint"], tuple(sorted((k, str(v)) for k, v in settings.items())))
        if key in seen_pairs:
            return
        seen_pairs.add(key)
        proposals.append({
            "repair_strategy": strategy,
            "failure_category": category,
            "failure_subcategory": subcategory,
            "parent_expression": parent_expression,
            "repaired_expression": expr,
            "settings": dict(settings),
            "notes": notes,
            "valid": validation["valid"],
            "validation_result": validation["validation_result"],
            "rejection_reason": validation["rejection_reason"],
            "operator_count": validation["operator_count"],
            "distinct_field_count": validation["distinct_field_count"],
            "field_ids": validation["fields"],
            "operators": validation["function_operators"],
            "expression_fingerprint": validation["fingerprint"],
            "canonical_ast_fingerprint": validation["canonical_ast_fingerprint"],
            "validation": validation,
        })

    base_decay = int(parent_settings.get("decay") or 4)
    base_trunc = float(parent_settings.get("truncation") or 0.08)
    base_neut = str(parent_settings.get("neutralization") or "SUBINDUSTRY").upper()

    for diag in diagnoses:
        if not diag.get("repairable"):
            continue
        cat = diag["category"]
        sub = diag["subcategory"]

        if sub == "operator_limit_exceeded" and fields:
            compact = _reduce_operator_count_candidate(fields, op_names)
            if compact:
                _emit(compact, parent_settings, cat, sub, "compact_operator_rewrite", "Rebuilt expression within 8-operator AST limit.")

        elif sub in ("high_turnover", "low_fitness"):
            # 1) Longer decay parameter
            higher_decay = min(20, max(base_decay + 4, int(round(base_decay * 1.8))))
            _emit(
                parent_expression,
                {**parent_settings, "decay": higher_decay},
                cat, sub, "increase_decay",
                f"Increased decay from {base_decay} to {higher_decay} to lower turnover and boost Fitness.",
            )
            # 2) Longer lookback windows
            widened = _bump_lookbacks(parent_expression, 2.0)
            if widened != parent_expression:
                _emit(
                    widened,
                    {**parent_settings, "decay": higher_decay},
                    cat, sub, "widen_lookback_windows",
                    "Doubled rolling window lookbacks to suppress high-frequency turnover.",
                )
            # 3) Wrap in ts_decay_linear if room remains under max_operators
            if "ts_decay_linear" in op_names and len(ast_operator_sequence(parent_expression)) < max_operators:
                _emit(
                    f"ts_decay_linear({parent_expression}, 10)",
                    {**parent_settings, "decay": min(16, base_decay + 2)},
                    cat, sub, "wrap_ts_decay_linear",
                    "Added ts_decay_linear(..., 10) smoothing inside 8-operator limit.",
                )

        elif sub == "concentrated_weight":
            tighter_trunc = min(base_trunc, 0.03)
            _emit(
                parent_expression,
                {**parent_settings, "truncation": tighter_trunc},
                cat, sub, "tighten_truncation",
                f"Reduced max single-stock truncation to {tighter_trunc}.",
            )
            if "winsorize" in op_names and len(ast_operator_sequence(parent_expression)) < max_operators:
                _emit(
                    f"winsorize({parent_expression}, std=3)",
                    {**parent_settings, "truncation": tighter_trunc},
                    cat, sub, "wrap_winsorize",
                    "Added winsorize(..., std=3) to suppress tail weight concentration.",
                )

        elif sub in ("low_sharpe", "low_sub_universe_sharpe", "low_asi_jpn_sharpe"):
            alt_neut = "INDUSTRY" if base_neut == "SUBINDUSTRY" else "SUBINDUSTRY"
            _emit(
                parent_expression,
                {**parent_settings, "neutralization": alt_neut, "truncation": min(base_trunc, 0.05)},
                cat, sub, "switch_neutralization",
                f"Switched neutralization from {base_neut} to {alt_neut}.",
            )
            shortened = _shrink_lookbacks(parent_expression, 0.5)
            if shortened != parent_expression:
                _emit(
                    shortened,
                    parent_settings,
                    cat, sub, "shorten_lookback_windows",
                    "Shortened rolling lookbacks to test faster signal responsiveness.",
                )
            if "group_rank" in op_names and len(ast_operator_sequence(parent_expression)) < max_operators:
                _emit(
                    f"group_rank({parent_expression}, industry)",
                    parent_settings,
                    cat, sub, "group_relative_transform",
                    "Applied group_rank(..., industry) to isolate intra-industry alpha.",
                )

        elif sub == "high_correlation":
            alt_neut = "SECTOR" if base_neut != "SECTOR" else "MARKET"
            _emit(
                parent_expression,
                {**parent_settings, "neutralization": alt_neut},
                cat, sub, "decorrelate_neutralization",
                f"Switched neutralization to {alt_neut} to reduce correlation.",
            )
            if len(fields) in (2, 3) and {"ts_corr", "ts_rank"} <= op_names and len(fields) == 2:
                _emit(
                    f"group_rank(ts_corr({fields[0]}, {fields[1]}, 60), industry)",
                    {**parent_settings, "neutralization": alt_neut},
                    cat, sub, "structural_rewrite_corr",
                    "Replaced linear combination with rolling ts_corr interaction.",
                )

        elif cat == CATEGORY_CONFIG:
            _emit(
                parent_expression,
                {**parent_settings, "neutralization": "SUBINDUSTRY", "truncation": 0.05},
                cat, sub, "normalize_config",
                "Reset neutralization/truncation to safe supported baseline.",
            )

    return proposals


def compare_parent_and_repair(parent_metrics: dict | None, repaired_metrics: dict | None) -> bool | None:
    """Return True if repaired strictly improves Sharpe+0.5*Fitness over parent."""
    if not isinstance(parent_metrics, dict) or not isinstance(repaired_metrics, dict):
        return None
    ps = parent_metrics.get("sharpe")
    pf = parent_metrics.get("fitness")
    rs = repaired_metrics.get("sharpe")
    rf = repaired_metrics.get("fitness")
    if None in (ps, pf, rs, rf):
        return None
    return (float(rs) + 0.5 * float(rf)) > (float(ps) + 0.5 * float(pf))
