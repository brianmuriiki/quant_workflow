"""Quantitative research hypothesis generation from actual metadata.

Hypotheses are research candidates, never validated alphas. Every field ID
and operator comes from the local catalogues and is verified before use.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.expression_intelligence.templates import (
    FAMILY_TEMPLATES,
    available_templates,
    field_term,
    render_template,
    select_template,
)
from brain_research.expression_intelligence.validator import (
    expression_fingerprint,
    validate_expression,
)

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_HYPOTHESES_PATH = ROOT / "knowledge" / "hypotheses" / "hypotheses.json"

HYPOTHESIS_FAMILIES = [
    {
        "code": "A",
        "key": "analyst_estimate_revisions",
        "label": "Analyst estimate revisions",
        "template_family": "analyst_estimate_revisions",
        "keywords": [
            "analyst",
            "estimate",
            "revision",
            "consensus",
            "forecast",
            "innovate",
            "increase",
            "decrease",
        ],
        "rationale": (
            "Analyst estimate revisions can diffuse gradually into prices "
            "because investors under-react to new information. A recent "
            "positive estimate change relative to its own history may "
            "carry information about future relative returns."
        ),
        "expected_signal_direction": (
            "Positive tilt toward positive estimate revisions; verify "
            "sign conventions per field before simulation."
        ),
        "neutralization": "SUBINDUSTRY",
        "decay": 4,
        "priority_base": 90,
    },
    {
        "code": "B",
        "key": "earnings_surprise",
        "label": "Earnings surprise",
        "template_family": "earnings_surprise",
        "keywords": [
            "earnings",
            "eps",
            "surprise",
            "guidance",
        ],
        "rationale": (
            "Earnings surprises and subsequent estimate adjustments can "
            "predict continued relative outperformance due to delayed "
            "investor reaction and analyst herding."
        ),
        "expected_signal_direction": (
            "Positive tilt toward positive surprise/earnings revisions."
        ),
        "neutralization": "SUBINDUSTRY",
        "decay": 4,
        "priority_base": 85,
    },
    {
        "code": "C",
        "key": "fundamental_quality",
        "label": "Fundamental quality",
        "template_family": "fundamental_quality",
        "keywords": [
            "fundamental",
            "revenue",
            "sales",
            "margin",
            "profit",
            "cash flow",
            "balance sheet",
            "book value",
            "debt",
            "asset",
            "equity",
            "income",
            "ebit",
            "nav",
        ],
        "rationale": (
            "Higher-quality fundamentals can earn a persistent premium and "
            "provide a diversified source of cross-sectional dispersion "
            "that is distinct from price-based signals."
        ),
        "expected_signal_direction": (
            "Positive tilt toward higher fundamental quality; some "
            "ratios require reverse interpretation."
        ),
        "neutralization": "INDUSTRY",
        "decay": 5,
        "priority_base": 85,
    },
    {
        "code": "D",
        "key": "relative_valuation",
        "label": "Relative valuation",
        "template_family": "relative_valuation",
        "keywords": [
            "valuation",
            "value",
            "pe ratio",
            "price to",
            "book value",
            "multiple",
            "discount",
        ],
        "rationale": (
            "Relative valuation measures capture compensation for "
            "fundamental risk and can mean-revert within industry peers "
            "over medium horizons."
        ),
        "expected_signal_direction": (
            "Direction depends on metric orientation (cheapness vs "
            "quality); verify field semantics."
        ),
        "neutralization": "INDUSTRY",
        "decay": 6,
        "priority_base": 75,
    },
    {
        "code": "E",
        "key": "price_momentum",
        "label": "Price momentum",
        "template_family": "price_momentum",
        "keywords": [
            "price",
            "return",
            "momentum",
            "technical",
            "close",
            "vwap",
        ],
        "rationale": (
            "Price and volume trends can persist because of gradual "
            "information diffusion and institutional herding."
        ),
        "expected_signal_direction": (
            "Positive tilt toward assets with stronger recent momentum."
        ),
        "neutralization": "INDUSTRY",
        "decay": 4,
        "priority_base": 70,
    },
    {
        "code": "F",
        "key": "reversal",
        "label": "Reversal",
        "template_family": "reversal",
        "keywords": [
            "price",
            "return",
            "reversal",
            "technical",
            "close",
            "oversold",
        ],
        "rationale": (
            "Short-horizon price moves can partially reverse due to "
            "liquidity provision and overreaction effects."
        ),
        "expected_signal_direction": (
            "Contrarian tilt after recent moves; template negates the "
            "standardized change."
        ),
        "neutralization": "INDUSTRY",
        "decay": 5,
        "priority_base": 65,
    },
    {
        "code": "G",
        "key": "volume_liquidity",
        "label": "Volume and liquidity",
        "template_family": "volume_liquidity",
        "keywords": [
            "volume",
            "liquidity",
            "turnover",
            "spread",
            "amount",
        ],
        "rationale": (
            "Volume and liquidity conditions affect price discovery and "
            "can proxy for attention and trading frictions."
        ),
        "expected_signal_direction": (
            "Direction depends on the liquidity proxy; validate before use."
        ),
        "neutralization": "INDUSTRY",
        "decay": 4,
        "priority_base": 65,
    },
    {
        "code": "H",
        "key": "predictive_model_signals",
        "label": "Predictive model signals",
        "template_family": "predictive_model_signals",
        "keywords": [
            "model",
            "predictive",
            "prediction",
            "score",
            "signal",
            "machine learning",
            "ai",
        ],
        "rationale": (
            "Precomputed predictive model scores aggregate multiple weak "
            "signals and may carry incremental information if not fully "
            "priced in by the market."
        ),
        "expected_signal_direction": (
            "Follow vendor score orientation after verifying sign and scale."
        ),
        "neutralization": "INDUSTRY",
        "decay": 5,
        "priority_base": 80,
    },
    {
        "code": "I",
        "key": "sentiment",
        "label": "Sentiment",
        "template_family": "sentiment",
        "keywords": [
            "sentiment",
            "opinion",
            "mood",
            "news",
            "social",
            "tone",
        ],
        "rationale": (
            "Sentiment changes can reflect investor attention shifts that "
            "diffuse into prices gradually, especially for "
            "less-followed names."
        ),
        "expected_signal_direction": (
            "Positive tilt toward improving sentiment; validate polarity."
        ),
        "neutralization": "SUBINDUSTRY",
        "decay": 5,
        "priority_base": 70,
    },
    {
        "code": "J",
        "key": "cross_category",
        "label": "Cross-category combinations",
        "template_family": "cross_category",
        "keywords": [],
        "rationale": (
            "Combining standardized signals from economically distinct "
            "categories can diversify signal-specific noise while "
            "preserving complementary information."
        ),
        "expected_signal_direction": (
            "Composite of both signals after cross-sectional "
            "standardization and industry neutralization."
        ),
        "neutralization": "SUBINDUSTRY",
        "decay": 4,
        "priority_base": 80,
    },
]

DEFAULT_EXPRESSION_PARAMS = {
    "d": 20,
    "window": 252,
}


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _clamp(value):
    return max(0.0, min(1.0, value))


def _searchable(field):
    parts = [
        field.get("id"),
        field.get("name"),
        field.get("description"),
        field.get("category"),
        field.get("subcategory"),
        field.get("dataset_id"),
        field.get("dataset_name"),
    ]
    parts.extend(field.get("themes") or [])
    return " ".join(str(part or "") for part in parts).lower()


def field_matches_profile(field, region, universe, delay):
    """Require explicit field-level compatibility evidence for the profile."""
    for observation in field.get("compatibility", []):
        if not isinstance(observation, dict):
            continue

        if (
            observation.get("region") == region
            and observation.get("universe") == universe
            and observation.get("delay") == delay
            and observation.get("evidence")
        ):
            return True

    return False


def profile_compatibility_evidence(field, region, universe, delay):
    return [
        observation
        for observation in field.get("compatibility", [])
        if isinstance(observation, dict)
        and observation.get("region") == region
        and observation.get("universe") == universe
        and observation.get("delay") == delay
    ]


def _metadata_score(field):
    keys = (
        "id",
        "dataset_id",
        "category",
        "subcategory",
        "type",
        "description",
        "coverage",
        "date_coverage",
    )
    present = sum(
        1
        for key in keys
        if field.get(key) not in (None, "")
    )
    return present / len(keys)


def _coverage_score(field):
    parts = []

    for key in ("coverage", "date_coverage"):
        value = field.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            parts.append(_clamp(float(value)))

    return sum(parts) / len(parts) if parts else 0.0


def _candidate_fields(
    fields,
    keywords,
    region,
    universe,
    delay,
):
    scored = []

    for field in fields:
        if not field_matches_profile(field, region, universe, delay):
            continue

        searchable = _searchable(field)
        hits = [
            keyword
            for keyword in keywords
            if keyword in searchable
        ]

        if not hits:
            continue

        relevance = _clamp(0.25 + 0.25 * len(hits))
        coverage = _coverage_score(field)
        metadata = _metadata_score(field)
        score = (
            0.55 * relevance
            + 0.25 * coverage
            + 0.20 * metadata
        )

        scored.append({
            "field": field,
            "relevance": relevance,
            "coverage": coverage,
            "metadata": metadata,
            "score": score,
            "keyword_hits": hits,
        })

    scored.sort(
        key=lambda item: (
            -item["score"],
            str(item["field"].get("id")),
        )
    )

    return scored


def _hypothesis_id(code, family_key, field_ids):
    raw = "|".join([family_key, *sorted(field_ids)])
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
    return f"H-{code}-{digest}"


def _priority(field_candidates, family):
    relevance = sum(
        item["relevance"] for item in field_candidates
    ) / len(field_candidates)
    coverage = sum(
        item["coverage"] for item in field_candidates
    ) / len(field_candidates)
    metadata = sum(
        item["metadata"] for item in field_candidates
    ) / len(field_candidates)
    base = family["priority_base"] / 100.0

    score = _clamp(
        0.35 * relevance
        + 0.25 * coverage
        + 0.15 * metadata
        + 0.25 * base
    )

    if score >= 0.75:
        label = "high"
    elif score >= 0.55:
        label = "medium"
    else:
        label = "low"

    return {
        "score": round(score, 4),
        "label": label,
        "components": {
            "relevance": round(relevance, 4),
            "coverage": round(coverage, 4),
            "metadata_quality": round(metadata, 4),
            "family_priority_base": round(base, 4),
        },
        "score_semantics": (
            "research_priority_metadata_not_alpha_performance"
        ),
        "explanation": (
            "Combines keyword relevance, data coverage, metadata "
            "completeness and a configured family research priority. "
            "Not a predicted alpha return."
        ),
    }


def _candidate_item(field, relevance=0.5, keyword_hits=None):
    coverage = _coverage_score(field)
    metadata = _metadata_score(field)
    return {
        "field": field,
        "relevance": relevance,
        "coverage": coverage,
        "metadata": metadata,
        "score": 0.6 * coverage + 0.4 * metadata,
        "keyword_hits": list(keyword_hits or []),
    }


def _supplement_same_category(primary, compatible_fields):
    """Pick a second verified field from the same category when possible.

    This keeps two-field expressions economically interpretable when only one
    field matches family keywords. Different datasets are preferred to reduce
    redundancy.
    """
    primary_field = primary["field"]
    category = str(primary_field.get("category") or "").lower()
    dataset_id = str(primary_field.get("dataset_id") or "")
    pool = []
    for field in compatible_fields:
        if field.get("id") == primary_field.get("id"):
            continue
        if category and str(field.get("category") or "").lower() != category:
            continue
        pool.append(_candidate_item(
            field,
            relevance=0.45,
            keyword_hits=["same_category_compatibility_supplement"],
        ))
    pool.sort(
        key=lambda item: (
            str(item["field"].get("dataset_id") or "") == dataset_id,
            -item["score"],
            str(item["field"].get("id")),
        )
    )
    return pool[0] if pool else None


def _render_multi_field_template(template, terms, params):
    return render_template(
        template,
        field_a=terms[0] if len(terms) > 0 else None,
        field_b=terms[1] if len(terms) > 1 else None,
        field_c=terms[2] if len(terms) > 2 else None,
        **params,
    )


def generate_hypotheses(
    field_catalogue,
    operator_index,
    region="CHN",
    universe="TOP2000U",
    delay=1,
    max_fields_per_hypothesis=3,
    expression_params=None,
    min_distinct_fields=2,
    max_distinct_fields=3,
):
    """Generate traceable, diversified multi-field hypotheses.

    Phase 2 requires every candidate expression to use exactly two or three
    distinct data fields (duplicate references count once). Expressions with
    fewer or more distinct fields are rejected, and duplicate expression
    fingerprints / field sets are not emitted twice.
    """
    if min_distinct_fields < 2 or max_distinct_fields < min_distinct_fields:
        raise ValueError(
            "Strict generation requires min_distinct_fields >= 2 and "
            "max_distinct_fields >= min_distinct_fields."
        )
    max_fields_per_hypothesis = max(
        min_distinct_fields,
        min(int(max_fields_per_hypothesis), int(max_distinct_fields)),
    )

    params = dict(DEFAULT_EXPRESSION_PARAMS)
    if expression_params:
        params.update(expression_params)

    fields = field_catalogue.get("fields", [])
    operator_names = operator_index.names()
    compatible_fields = [
        field for field in fields
        if isinstance(field, dict)
        and field_matches_profile(field, region, universe, delay)
    ]

    hypotheses = []
    family_status = []
    seen_expression_fingerprints = set()
    seen_field_sets = set()

    for family in HYPOTHESIS_FAMILIES:
        family_key = family["key"]
        template_family = family["template_family"]
        templates = available_templates(
            template_family, operator_names
        )

        if not templates:
            family_status.append({
                "family_code": family["code"],
                "family_key": family_key,
                "label": family["label"],
                "status": "skipped",
                "reason": "no_available_template_operators",
                "candidate_field_count": 0,
                "hypothesis_ids": [],
            })
            continue

        selected = []
        target_count = min_distinct_fields
        available_counts = sorted({
            int(template.get("field_count", 2))
            for template in templates
        })

        if family_key == "cross_category":
            candidates = [
                _candidate_item(field, keyword_hits=["cross_category"])
                for field in compatible_fields
            ]
            candidates.sort(
                key=lambda item: (
                    -item["score"],
                    str(item["field"].get("id")),
                )
            )
            preferred = min(
                max_distinct_fields,
                max(available_counts) if available_counts else 2,
            )
            if preferred < min_distinct_fields:
                family_status.append({
                    "family_code": family["code"],
                    "family_key": family_key,
                    "label": family["label"],
                    "status": "skipped",
                    "reason": "no_template_matching_field_count_rule",
                    "candidate_field_count": 0,
                    "hypothesis_ids": [],
                })
                continue
            used_categories = set()
            for candidate in candidates:
                category = str(
                    candidate["field"].get("category") or ""
                ).lower()
                if not category or category in used_categories:
                    continue
                selected.append(candidate)
                used_categories.add(category)
                if len(selected) >= preferred:
                    break
            if len(selected) < min_distinct_fields:
                family_status.append({
                    "family_code": family["code"],
                    "family_key": family_key,
                    "label": family["label"],
                    "status": "skipped",
                    "reason": (
                        "need_two_categories_with_verified_compatibility"
                    ),
                    "candidate_field_count": len(selected),
                    "hypothesis_ids": [],
                })
                continue
            target_count = len(selected)
        else:
            candidates = _candidate_fields(
                fields,
                family["keywords"],
                region,
                universe,
                delay,
            )
            if not candidates:
                family_status.append({
                    "family_code": family["code"],
                    "family_key": family_key,
                    "label": family["label"],
                    "status": "skipped",
                    "reason": "no_matching_verified_fields",
                    "candidate_field_count": 0,
                    "hypothesis_ids": [],
                })
                continue
            selected = candidates[:min_distinct_fields]
            if len(selected) < min_distinct_fields:
                supplement = _supplement_same_category(
                    selected[0], compatible_fields
                )
                if supplement is not None:
                    selected.append(supplement)
            if len(selected) < min_distinct_fields:
                family_status.append({
                    "family_code": family["code"],
                    "family_key": family_key,
                    "label": family["label"],
                    "status": "skipped",
                    "reason": (
                        "insufficient_distinct_verified_fields_for_"
                        "strict_2_or_3_rule"
                    ),
                    "candidate_field_count": len(selected),
                    "hypothesis_ids": [],
                })
                continue
            # Avoid near-identical candidates: if the top field set was
            # already used by another family, try an alternative pairing
            # from the verified candidate pool before skipping.
            if min_distinct_fields == 2:
                chosen_pair = selected[:2]
                alternative = None
                for index, primary in enumerate(candidates):
                    for other in candidates[index + 1:]:
                        pair = (primary, other)
                        if {pair[0]["field"].get("id"),
                                pair[1]["field"].get("id")} != {
                            chosen_pair[0]["field"].get("id"),
                            chosen_pair[1]["field"].get("id")
                        }:
                            alternative = list(pair)
                            break
                    if alternative:
                        break
                if alternative and tuple(sorted(
                    item["field"].get("id") for item in selected
                )) in seen_field_sets:
                    selected = alternative
            # Use a template matching the selected count (2 or 3 fields).
            if len(selected) not in available_counts:
                # Try extending to a supported three-field template when
                # available and enough distinct candidates exist.
                fallback = None
                if 2 in available_counts:
                    selected = selected[:2]
                    fallback = 2
                if fallback is None:
                    family_status.append({
                        "family_code": family["code"],
                        "family_key": family_key,
                        "label": family["label"],
                        "status": "skipped",
                        "reason": "no_template_matching_field_count_rule",
                        "candidate_field_count": len(selected),
                        "hypothesis_ids": [],
                    })
                    continue
            target_count = len(selected)

        field_ids = []
        terms = []
        for item in selected:
            field_id = item["field"].get("id")
            if field_id and field_id not in field_ids:
                field_ids.append(field_id)
                terms.append(field_term(item["field"], operator_names))
        if not (min_distinct_fields <= len(field_ids) <= max_distinct_fields):
            family_status.append({
                "family_code": family["code"],
                "family_key": family_key,
                "label": family["label"],
                "status": "skipped",
                "reason": "strict_field_count_rule_not_satisfied",
                "candidate_field_count": len(field_ids),
                "hypothesis_ids": [],
            })
            continue

        template = select_template(templates, len(field_ids))
        required_operators = list(template["required_operators"])
        if terms != field_ids:
            required_operators.append("vec_avg")
        expression = _render_multi_field_template(
            template, terms, params
        )
        validation = validate_expression(
            expression,
            field_catalogue,
            operator_index,
            field_count_rule=(min_distinct_fields, max_distinct_fields),
        )

        if not validation["valid"]:
            family_status.append({
                "family_code": family["code"],
                "family_key": family_key,
                "label": family["label"],
                "status": "skipped",
                "reason": "template_validation_failed",
                "errors": validation["errors"],
                "candidate_field_count": len(field_ids),
                "hypothesis_ids": [],
            })
            continue

        distinct_used = sorted(validation["fields"])
        field_set_key = tuple(distinct_used)
        expression_key = validation["fingerprint"]
        if (
            expression_key in seen_expression_fingerprints
            or field_set_key in seen_field_sets
        ):
            family_status.append({
                "family_code": family["code"],
                "family_key": family_key,
                "label": family["label"],
                "status": "skipped",
                "reason": "duplicate_expression_or_field_set",
                "candidate_field_count": len(field_ids),
                "hypothesis_ids": [],
            })
            continue
        seen_expression_fingerprints.add(expression_key)
        seen_field_sets.add(field_set_key)

        all_selected_fields = [item["field"] for item in selected]
        dataset_ids = sorted({
            str(field.get("dataset_id"))
            for field in all_selected_fields
            if field.get("dataset_id")
        })
        field_evidence = {
            field["id"]: profile_compatibility_evidence(
                field, region, universe, delay
            )
            for field in all_selected_fields
        }
        hypothesis_id = _hypothesis_id(
            family["code"], family_key, field_ids
        )

        hypothesis = {
            "hypothesis_id": hypothesis_id,
            "research_family": family["label"],
            "family_code": family["code"],
            "family_key": family_key,
            "title": (
                f"{family['label']}: {', '.join(field_ids)}"
            ),
            "economic_rationale": family["rationale"],
            "required_fields": field_ids,
            "context_fields": [],
            "required_field_details": [
                {
                    "id": field.get("id"),
                    "dataset_id": field.get("dataset_id"),
                    "dataset_name": field.get("dataset_name"),
                    "category": field.get("category"),
                    "subcategory": field.get("subcategory"),
                    "type": field.get("type"),
                    "description": field.get("description"),
                    "compatibility": profile_compatibility_evidence(
                        field, region, universe, delay
                    ),
                    "matched_keywords": next(
                        (
                            item["keyword_hits"]
                            for item in selected
                            if item["field"].get("id")
                            == field.get("id")
                        ),
                        [],
                    ),
                }
                for field in all_selected_fields
            ],
            "dataset_ids": dataset_ids,
            "required_operators": required_operators,
            "operator_availability": {
                "verified_in_catalogue": all(
                    operator_index.has(operator)
                    for operator in required_operators
                ),
                "catalogue_operator_count": len(operator_names),
            },
            "expected_signal_direction": family[
                "expected_signal_direction"
            ],
            "neutralization_proposal": family["neutralization"],
            "decay_proposal": family["decay"],
            "region": region,
            "universe": universe,
            "delay": delay,
            "distinct_field_count": len(distinct_used),
            "field_count_rule": [min_distinct_fields, max_distinct_fields],
            "field_count_compliant": True,
            "field_compatibility_evidence": field_evidence,
            "known_limitations": [
                "Hypothesis has not been simulated; profitability is unproven.",
                "Signal direction depends on exact field definition and sign.",
                "Coverage, survivorship and universe effects must be tested "
                "in simulation.",
                "Neutralization, decay and horizon proposals are starting "
                "points only.",
                "Expressions are restricted to two or three distinct data "
                "fields by the configured Phase 2 rule.",
            ],
            "research_priority": _priority(selected, family),
            "template": {
                "name": template["name"],
                "description": template["description"],
                "expression_template": template["expression_template"],
                "parameters": dict(params),
                "candidate_expression": expression,
                "expression_fingerprint": validation["fingerprint"],
            },
            "candidate_expression": expression,
            "status": "hypothesis",
            "alpha_validation_status": "not_simulated",
            "is_validated_alpha": False,
        }

        hypotheses.append(hypothesis)
        family_status.append({
            "family_code": family["code"],
            "family_key": family_key,
            "label": family["label"],
            "status": "generated",
            "reason": None,
            "candidate_field_count": len(field_ids),
            "distinct_field_count": len(distinct_used),
            "hypothesis_ids": [hypothesis_id],
        })

    return {
        "schema_version": 2,
        "generated_at": _utc_now(),
        "profile": {
            "region": region,
            "universe": universe,
            "delay": delay,
        },
        "field_rule": {
            "min_distinct_fields": min_distinct_fields,
            "max_distinct_fields": max_distinct_fields,
            "duplicate_references_count_once": True,
            "forbid_duplicate_field_sets": True,
        },
        "source_catalogues": {
            "field_catalogue_field_count": len(fields),
            "field_catalogue_generated_at": field_catalogue.get(
                "generated_at"
            ),
            "operator_catalogue_operator_count": len(operator_names),
        },
        "disclaimer": (
            "Hypotheses are metadata-grounded research candidates, not "
            "validated alphas. Profitability requires authorized "
            "simulation evidence."
        ),
        "expression_parameters": dict(params),
        "hypothesis_count": len(hypotheses),
        "family_status": family_status,
        "families": [
            {
                "code": family["code"],
                "key": family["key"],
                "label": family["label"],
            }
            for family in HYPOTHESIS_FAMILIES
        ],
        "hypotheses": hypotheses,
    }


def save_hypotheses(report, path=DEFAULT_HYPOTHESES_PATH):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".json.tmp")

    with temporary.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
        file.write("\n")

    temporary.replace(destination)
    return destination


def load_hypotheses(path=DEFAULT_HYPOTHESES_PATH):
    with Path(path).open(encoding="utf-8") as file:
        return json.load(file)
