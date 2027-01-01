"""Reusable Fast Expression templates using only catalogued operators.

Templates are research scaffolds. They are not validated alphas and never
imply profitability. Every Phase 2 template combines two or three distinct
data fields so hypotheses satisfy the strict distinct-field rule.
"""

from __future__ import annotations

FAMILY_TEMPLATES = {
    "analyst_estimate_revisions": [
        {
            "name": "revision_pair_composite",
            "field_count": 2,
            "expression_template": (
                "group_neutralize(add("
                "rank(ts_zscore(ts_delta({field_a}, {d}), {window})), "
                "rank(ts_zscore(ts_delta({field_b}, {d}), {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_zscore", "ts_delta",
            ],
            "description": (
                "Composite of two distinct standardized analyst estimate "
                "revision signals, neutralized within subindustry."
            ),
        },
        {
            "name": "revision_dispersion",
            "field_count": 2,
            "expression_template": (
                "group_neutralize(subtract("
                "rank(ts_zscore(ts_delta({field_a}, {d}), {window})), "
                "rank(ts_zscore(ts_delta({field_b}, {d}), {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "subtract", "rank", "ts_zscore",
                "ts_delta",
            ],
            "description": (
                "Dispersion between two distinct analyst revision signals; "
                "captures disagreement rather than a single signal level."
            ),
        },
    ],
    "earnings_surprise": [
        {
            "name": "surprise_level_pair",
            "field_count": 2,
            "expression_template": (
                "group_neutralize(add("
                "rank(ts_zscore(ts_mean({field_a}, {d}), {window})), "
                "rank(ts_zscore({field_b}, {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_zscore", "ts_mean",
            ],
            "description": (
                "Smoothed earnings-surprise signal combined with a second "
                "distinct earnings-related field."
            ),
        },
    ],
    "fundamental_quality": [
        {
            "name": "quality_pair_composite",
            "field_count": 2,
            "expression_template": (
                "group_neutralize(add("
                "rank(ts_zscore({field_a}, {window})), "
                "rank(ts_zscore({field_b}, {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_zscore",
            ],
            "description": (
                "Subindustry-neutral composite of two distinct standardized "
                "fundamental quality fields."
            ),
        },
    ],
    "relative_valuation": [
        {
            "name": "valuation_pair_group_rank",
            "field_count": 2,
            "expression_template": (
                "group_rank(add("
                "ts_zscore({field_a}, {window}), "
                "ts_zscore({field_b}, {window})"
                "), subindustry)"
            ),
            "required_operators": [
                "group_rank", "add", "ts_zscore",
            ],
            "description": (
                "Industry-relative rank of two distinct standardized "
                "valuation fields."
            ),
        },
    ],
    "price_momentum": [
        {
            "name": "momentum_pair_composite",
            "field_count": 2,
            "expression_template": (
                "group_neutralize(add("
                "rank(ts_rank(ts_delta({field_a}, {d}), {window})), "
                "rank(ts_zscore({field_b}, {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_rank", "ts_delta",
                "ts_zscore",
            ],
            "description": (
                "Recent-change rank of one price/volume field combined "
                "with standardized level of a distinct field."
            ),
        },
    ],
    "reversal": [
        {
            "name": "negated_pair_reversal",
            "field_count": 2,
            "expression_template": (
                "-group_neutralize(add("
                "rank(ts_zscore(ts_delta({field_a}, {d}), {window})), "
                "rank(ts_zscore(ts_delta({field_b}, {d}), {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_zscore", "ts_delta",
            ],
            "description": (
                "Negated composite standardized change of two distinct "
                "price/volume fields for reversal research."
            ),
        },
    ],
    "volume_liquidity": [
        {
            "name": "liquidity_pair_composite",
            "field_count": 2,
            "expression_template": (
                "group_neutralize(add("
                "rank(ts_mean({field_a}, {d})), "
                "rank(ts_zscore({field_b}, {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_mean", "ts_zscore",
            ],
            "description": (
                "Composite of smoothed liquidity/volume level and a second "
                "distinct standardized turnover-related field."
            ),
        },
    ],
    "predictive_model_signals": [
        {
            "name": "model_pair_composite",
            "field_count": 2,
            "expression_template": (
                "group_neutralize(add("
                "rank(ts_mean({field_a}, {d})), "
                "rank(ts_zscore({field_b}, {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_mean", "ts_zscore",
            ],
            "description": (
                "Composite of two distinct predictive model score fields "
                "after smoothing and standardization."
            ),
        },
    ],
    "sentiment": [
        {
            "name": "sentiment_pair_composite",
            "field_count": 2,
            "expression_template": (
                "group_neutralize(add("
                "rank(ts_zscore(ts_mean({field_a}, {d}), {window})), "
                "rank(ts_zscore({field_b}, {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_zscore", "ts_mean",
            ],
            "description": (
                "Composite of two distinct standardized sentiment or "
                "attention fields."
            ),
        },
    ],
    "cross_category": [
        {
            "name": "cross_category_pair_neutralized",
            "field_count": 2,
            "expression_template": (
                "group_neutralize(add("
                "rank(ts_zscore({field_a}, {window})), "
                "rank(ts_zscore({field_b}, {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_zscore",
            ],
            "description": (
                "Industry-neutralized combination of two standardized "
                "signals from different categories."
            ),
        },
        {
            "name": "cross_category_triple_neutralized",
            "field_count": 3,
            "expression_template": (
                "group_neutralize(add(add("
                "rank(ts_zscore({field_a}, {window})), "
                "rank(ts_zscore({field_b}, {window}))), "
                "rank(ts_zscore({field_c}, {window}))"
                "), subindustry)"
            ),
            "required_operators": [
                "group_neutralize", "add", "rank", "ts_zscore",
            ],
            "description": (
                "Industry-neutralized combination of three standardized "
                "signals from distinct categories."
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


def select_template(templates, field_count):
    """Pick the first available template requiring exactly ``field_count``."""
    for template in templates:
        if int(template.get("field_count", 2)) == int(field_count):
            return template
    return None


def render_template(
    template,
    field=None,
    field_a=None,
    field_b=None,
    field_c=None,
    d=20,
    window=252,
):
    """Fill a template with verified field IDs; unknown placeholders error."""
    values = {
        "field": field,
        "field_a": field_a,
        "field_b": field_b,
        "field_c": field_c,
        "d": d,
        "window": window,
    }

    return template["expression_template"].format(**values)
