"""Reusable Fast Expression templates using only catalogued operators.

Templates are research scaffolds. They are not validated alphas and never
imply profitability.
"""

from __future__ import annotations

FAMILY_TEMPLATES = {
    "analyst_estimate_revisions": [
        {
            "name": "ts_delta_zscore",
            "expression_template": "ts_zscore(ts_delta({field}, {d}), {window})",
            "required_operators": ["ts_zscore", "ts_delta"],
            "description": (
                "Recent change in the estimate signal normalized by its "
                "own time-series dispersion."
            ),
        },
        {
            "name": "ts_rank_delta",
            "expression_template": "ts_rank(ts_delta({field}, {d}), {window})",
            "required_operators": ["ts_rank", "ts_delta"],
            "description": (
                "Time-series rank of the recent change in the signal."
            ),
        },
    ],
    "earnings_surprise": [
        {
            "name": "mean_zscore",
            "expression_template": "ts_zscore(ts_mean({field}, {d}), {window})",
            "required_operators": ["ts_zscore", "ts_mean"],
            "description": (
                "Smoothed signal standardized by its own history."
            ),
        },
        {
            "name": "rank_level",
            "expression_template": "rank(ts_zscore({field}, {window}))",
            "required_operators": ["rank", "ts_zscore"],
            "description": "Cross-sectional rank of the time-series z-score.",
        },
    ],
    "fundamental_quality": [
        {
            "name": "rank_zscore",
            "expression_template": "rank(ts_zscore({field}, {window}))",
            "required_operators": ["rank", "ts_zscore"],
            "description": (
                "Cross-sectional rank of the standardized fundamental signal."
            ),
        },
    ],
    "relative_valuation": [
        {
            "name": "group_rank_zscore",
            "expression_template": (
                "group_rank(ts_zscore({field}, {window}), subindustry)"
            ),
            "required_operators": ["group_rank", "ts_zscore"],
            "description": (
                "Industry-relative rank after time-series standardization."
            ),
        },
    ],
    "price_momentum": [
        {
            "name": "ts_rank_delta",
            "expression_template": "ts_rank(ts_delta({field}, {d}), {window})",
            "required_operators": ["ts_rank", "ts_delta"],
            "description": "Time-series rank of recent price/volume change.",
        },
    ],
    "reversal": [
        {
            "name": "negated_delta_zscore",
            "expression_template": (
                "-ts_zscore(ts_delta({field}, {d}), {window})"
            ),
            "required_operators": ["ts_zscore", "ts_delta"],
            "description": (
                "Negated standardized recent change for reversal research."
            ),
        },
    ],
    "volume_liquidity": [
        {
            "name": "rank_mean",
            "expression_template": "rank(ts_mean({field}, {d}))",
            "required_operators": ["rank", "ts_mean"],
            "description": (
                "Cross-sectional rank of smoothed volume/liquidity."
            ),
        },
    ],
    "predictive_model_signals": [
        {
            "name": "rank_mean",
            "expression_template": "rank(ts_mean({field}, {d}))",
            "required_operators": ["rank", "ts_mean"],
            "description": "Cross-sectional rank of a smoothed model score.",
        },
    ],
    "sentiment": [
        {
            "name": "mean_zscore",
            "expression_template": "ts_zscore(ts_mean({field}, {d}), {window})",
            "required_operators": ["ts_zscore", "ts_mean"],
            "description": "Standardized smoothed sentiment signal.",
        },
    ],
    "cross_category": [
        {
            "name": "rank_sum_neutralized",
            "expression_template": (
                "group_neutralize("
                "add(rank(ts_zscore({field_a}, {window})), "
                "rank(ts_zscore({field_b}, {window}))), "
                "subindustry)"
            ),
            "required_operators": [
                "group_neutralize",
                "add",
                "rank",
                "ts_zscore",
            ],
            "description": (
                "Industry-neutralized combination of two standardized "
                "signals from different categories."
            ),
        },
    ],
}


def available_templates(family, operator_names):
    """Return templates whose required operators are all catalogued."""
    known = {str(name).lower() for name in operator_names}
    templates = []

    for template in FAMILY_TEMPLATES.get(family, []):
        if all(
            operator in known
            for operator in template["required_operators"]
        ):
            templates.append(dict(template))

    return templates


def render_template(
    template,
    field=None,
    field_a=None,
    field_b=None,
    d=20,
    window=252,
):
    """Fill a template with verified field IDs; unknown placeholders error."""
    values = {
        "field": field,
        "field_a": field_a,
        "field_b": field_b,
        "d": d,
        "window": window,
    }

    return template["expression_template"].format(**values)
