"""Mathematically distinct expression generator enforcing 2/3 fields & <=8 ops.

Every candidate expression returned by this module is validated through the
centralized AST validator (``field_count_rule="2_or_3"``, ``max_operators=8``).
Raw arithmetic symbols (``+``, ``-``, ``*``, ``/``) are used cleanly where
appropriate and are not counted as BRAIN function operators.
"""

from __future__ import annotations

from typing import Any

from brain_research.expression_intelligence.validator import validate_expression


def _wrap_field(field_id: str, field_meta: dict[str, Any] | None, operator_names: set[str]) -> str:
    """Wrap VECTOR fields in ``vec_avg`` when catalogued; leave MATRIX bare."""
    ftype = str((field_meta or {}).get("type") or "").upper()
    if ftype == "VECTOR" and "vec_avg" in operator_names:
        return f"vec_avg({field_id})"
    return field_id


def _field_meta_map(field_catalogue: dict) -> dict[str, dict]:
    return {
        str(f["id"]): f
        for f in (field_catalogue or {}).get("fields", [])
        if isinstance(f, dict) and f.get("id")
    }


def _structure_blueprints(
    wrapped: list[str],
    lookback: int,
    short_lookback: int,
    group: str,
    operator_names: set[str],
) -> list[tuple[str, str]]:
    """Return ``(structure_name, expression)`` pairs, each <= 8 BRAIN ops."""
    count = len(wrapped)
    a, b = wrapped[0], wrapped[1]
    c = wrapped[2] if count == 3 else None
    blueprints: list[tuple[str, str]] = []

    if count == 2:
        if {"rank", "ts_zscore", "ts_decay_linear"} <= operator_names:
            blueprints.append((
                "rank_ts_zscore_sum_decay",
                f"ts_decay_linear(rank(ts_zscore({a}, {lookback})) + rank(ts_zscore({b}, {lookback})), {short_lookback})",
            ))
        if {"ts_rank", "group_neutralize", "winsorize"} <= operator_names:
            blueprints.append((
                "group_neutralize_ts_rank_diff",
                f"group_neutralize(winsorize(ts_rank({a}, {lookback}), std=3) - winsorize(ts_rank({b}, {lookback}), std=3), {group})",
            ))
        if {"zscore", "ts_mean", "ts_delta", "signed_power"} <= operator_names:
            blueprints.append((
                "signed_power_zscore_delta",
                f"signed_power(zscore(ts_mean({a}, {short_lookback})) - zscore(ts_delta({b}, {lookback})), 0.7)",
            ))
        if {"ts_corr", "group_rank", "ts_decay_linear"} <= operator_names:
            blueprints.append((
                "group_rank_ts_corr_decay",
                f"group_rank(ts_decay_linear(ts_corr({a}, {b}, {lookback}), {short_lookback}), {group})",
            ))
        if {"vector_neut", "ts_zscore", "ts_mean", "ts_decay_linear"} <= operator_names:
            blueprints.append((
                "vector_neut_zscore_decay",
                f"vector_neut(ts_decay_linear(-ts_zscore({a}, {short_lookback}), {short_lookback}), ts_mean({b}, {lookback}))",
            ))
        if {"quantile", "ts_decay_linear", "ts_av_diff", "zscore"} <= operator_names:
            blueprints.append((
                "quantile_ratio_decay",
                f"quantile(ts_decay_linear(zscore(ts_av_diff({a}, {lookback})) - zscore({b}), {short_lookback}), driver=\"gaussian\")",
            ))
        if {"ts_ir", "rank", "group_scale"} <= operator_names:
            blueprints.append((
                "group_scale_ratio_ts_ir",
                f"group_scale(rank(ts_ir({a}, {lookback})) - rank(ts_ir({b}, {short_lookback})), {group})",
            ))
        if {"ts_regression", "ts_rank"} <= operator_names:
            blueprints.append((
                "ts_rank_regression_residual",
                f"ts_rank(ts_regression({a}, {b}, {lookback}, rettype=0), {lookback})",
            ))
        if {"rank", "divide"} <= operator_names:
            blueprints.append((
                "ratio_rank",
                f"rank({a} / (abs({b}) + 0.01))" if "abs" in operator_names else f"rank(divide({a}, {b}))",
            ))
        if {"rank", "subtract"} <= operator_names:
            blueprints.append((
                "simple_rank_spread",
                f"rank({a}) - rank({b})",
            ))
        if {"rank", "add"} <= operator_names:
            blueprints.append((
                "simple_rank_sum",
                f"rank({a}) + rank({b})",
            ))
    else:
        assert c is not None
        if {"rank", "ts_zscore", "ts_decay_linear"} <= operator_names:
            blueprints.append((
                "triple_rank_ts_zscore_decay",
                f"ts_decay_linear(rank(ts_zscore({a}, {lookback})) + rank({b}) - rank(ts_zscore({c}, {lookback})), {short_lookback})",
            ))
        if {"group_neutralize", "rank", "ts_mean"} <= operator_names:
            blueprints.append((
                "triple_group_neutralize_mean",
                f"group_neutralize(rank(ts_mean({a}, {short_lookback})) + rank(ts_mean({b}, {lookback})) - rank({c}), {group})",
            ))
        if {"zscore", "winsorize", "ts_decay_linear"} <= operator_names:
            blueprints.append((
                "triple_winsorized_zscore_decay",
                f"ts_decay_linear(winsorize(zscore({a}), std=3) + winsorize(zscore({b}), std=3) - zscore({c}), {short_lookback})",
            ))
        if {"ts_rank", "group_rank", "ts_decay_linear"} <= operator_names:
            blueprints.append((
                "triple_group_rank_ts_rank",
                f"group_rank(ts_decay_linear(ts_rank({a}, {lookback}) + ts_rank({b}, {lookback}) - ts_rank({c}, {lookback}), {short_lookback}), {group})",
            ))
        if {"vector_neut", "ts_zscore", "ts_mean", "rank"} <= operator_names:
            blueprints.append((
                "triple_vector_neut_composite",
                f"vector_neut(rank({a}) - ts_zscore({b}, {short_lookback}), ts_mean({c}, {lookback}))",
            ))
        if {"trade_when", "ts_mean", "rank", "ts_zscore"} <= operator_names:
            blueprints.append((
                "triple_trade_when_gated",
                f"trade_when({a} > ts_mean({a}, {short_lookback}), rank({b}) - rank(ts_zscore({c}, {lookback})), -1)",
            ))
        if {"quantile", "ts_zscore", "rank"} <= operator_names:
            blueprints.append((
                "triple_gaussian_quantile",
                f"quantile(rank({a}) + rank({b}) - ts_zscore({c}, {lookback}), driver=\"gaussian\")",
            ))
        if {"rank"} <= operator_names:
            blueprints.append((
                "triple_simple_rank_mix",
                f"rank({a}) + rank({b}) - rank({c})",
            ))
    return blueprints


def generate_initial_expressions(
    hypothesis: dict,
    field_catalogue: dict,
    operator_index: Any,
    *,
    lookback: int = 60,
    short_lookback: int = 10,
    group: str = "subindustry",
    max_operators: int = 8,
    max_candidates: int = 8,
) -> list[dict]:
    """Generate validated, structurally distinct initial expressions."""
    fields = list(dict.fromkeys(str(f) for f in hypothesis.get("required_fields", []) if f))
    if len(fields) not in (2, 3):
        return []
    fmap = _field_meta_map(field_catalogue)
    op_names = set(operator_index.names())
    wrapped = [_wrap_field(fid, fmap.get(fid), op_names) for fid in fields]

    candidates = []
    for name, expr in _structure_blueprints(wrapped, lookback, short_lookback, group, op_names):
        if len(candidates) >= max_candidates:
            break
        validation = validate_expression(
            expr,
            field_catalogue,
            operator_index,
            field_count_rule="2_or_3",
            max_operators=max_operators,
        )
        candidates.append({
            "structure_name": name,
            "expression": expr,
            "validation": validation,
            "valid": validation["valid"],
            "operator_count": validation["operator_count"],
            "distinct_field_count": validation["distinct_field_count"],
            "field_ids": validation["fields"],
            "validation_result": validation["validation_result"],
            "rejection_reason": validation["rejection_reason"],
            "expression_fingerprint": validation["fingerprint"],
            "canonical_ast_fingerprint": validation["canonical_ast_fingerprint"],
            "lookbacks": [short_lookback, lookback],
        })
    return candidates
