"""Targeted automatic repair engine respecting 2/3 fields & <=8 operators.

Every repaired candidate is strictly validated through ``validate_expression``
with ``field_count_rule="2_or_3"`` and ``max_operators=8`` before returning.
Repairs never bypass BRAIN limits or mislabel failed checks as passed.
"""

from __future__ import annotations

from typing import Any, Callable

from brain_research.expression_intelligence.validator import (
    ExpressionSyntaxError,
    ast_operator_sequence,
    expression_fingerprint,
    tokenize,
    validate_expression,
)
from brain_research.hypothesis_optimization.failure_diagnosis import CATEGORY_CONFIG


def _is_window(signature: dict, position: int, keyword: str | None) -> bool:
    """Return True when an argument is the operator's lookback window.

    The operator catalogue names that parameter ``d``, either positionally
    (``ts_mean(x, d)``) or as a default (``ts_backfill(x, lookback = d)``).
    """
    names = list(signature["positional_params"]) + list(signature["named_params"])
    name = keyword or (names[position] if position < len(names) else None)
    return name == "d" or signature["named_params"].get(name) == "d"


def _rescale_lookbacks(
    expression: str, operator_index: Any, rescale: Callable[[int], int]
) -> str:
    """Rewrite lookback windows only; exponents and constants stay as they are."""
    try:
        tokens = tokenize(expression)
    except ExpressionSyntaxError:
        return expression

    edits = []
    calls: list[list] = []  # open parentheses: [signature, position, keyword]
    for index, (kind, value, start) in enumerate(tokens):
        previous = tokens[index - 1] if index else ("EOF", None, 0)
        if value == "(" and kind == "OP":
            entry = operator_index.get(previous[1]) if previous[0] == "IDENT" else None
            calls.append([entry["signature"] if entry else None, 0, None])
        elif value == ")" and kind == "OP" and calls:
            calls.pop()
        elif value == "," and kind == "OP" and calls:
            calls[-1][1:] = [calls[-1][1] + 1, None]
        elif value == "=" and kind == "OP" and calls and previous[0] == "IDENT":
            calls[-1][2] = previous[1].lower()
        elif kind == "NUMBER" and value.isdigit() and calls and calls[-1][0]:
            is_whole_argument = (
                previous[1] in ("(", ",", "=") and tokens[index + 1][1] in (",", ")")
            )
            if is_whole_argument and _is_window(*calls[-1]):
                edits.append((start, value, str(rescale(int(value)))))

    for start, old, new in reversed(edits):
        expression = expression[:start] + new + expression[start + len(old):]
    return expression


def _bump_lookbacks(expression: str, operator_index: Any, factor: float = 2.0, cap: int = 250) -> str:
    """Lengthen lookback windows, leaving 1-day and over-cap windows alone."""
    def _longer(days: int) -> int:
        if days <= 1 or days > cap:
            return days
        return min(cap, max(days + 5, int(round(days * factor))))

    return _rescale_lookbacks(expression, operator_index, _longer)


def _shrink_lookbacks(expression: str, operator_index: Any, factor: float = 0.5, floor: int = 5) -> str:
    """Shorten lookback windows down to a floor."""
    def _shorter(days: int) -> int:
        if days <= floor or days > 250:
            return days
        return max(floor, int(round(days * factor)))

    return _rescale_lookbacks(expression, operator_index, _shorter)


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

    def _key(fingerprint: str, settings: dict) -> tuple[str, tuple]:
        return fingerprint, tuple(sorted((k, str(v)) for k, v in settings.items()))

    # Starting with the parent drops repairs that would change nothing.
    seen_pairs = {_key(expression_fingerprint(parent_expression), parent_settings)}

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
        key = _key(validation["fingerprint"], settings)
        if key in seen_pairs:
            return
        seen_pairs.add(key)
        proposals.append({
            "repair_strategy": strategy,
            "failure_category": category,
            "failure_subcategory": subcategory,
            "parent_expression": parent_expression,
            "repaired_expression": expr,
            "parent_settings": dict(parent_settings),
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

    decay = parent_settings.get("decay")
    base_decay = 4 if decay is None else int(decay)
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
            higher_decay = max(
                base_decay, min(20, max(base_decay + 4, int(round(base_decay * 1.8))))
            )
            _emit(
                parent_expression,
                {**parent_settings, "decay": higher_decay},
                cat, sub, "increase_decay",
                f"Increased decay from {base_decay} to {higher_decay} to lower turnover and boost Fitness.",
            )
            # 2) Longer lookback windows
            widened = _bump_lookbacks(parent_expression, operator_index)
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
                    {**parent_settings, "decay": max(base_decay, min(16, base_decay + 2))},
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
            shortened = _shrink_lookbacks(parent_expression, operator_index)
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
