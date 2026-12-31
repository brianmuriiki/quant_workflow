"""Field Scout: transparent metadata-driven field prioritization.

All scores are research-priority and metadata-quality signals. They are never
presented as predicted alpha returns or performance evidence.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

SCORE_WEIGHTS = {
    "metadata_quality": 0.20,
    "research_relevance": 0.30,
    "coverage": 0.20,
    "compatibility_evidence": 0.15,
    "exploration_priority": 0.15,
}

SCORE_SEMANTICS = (
    "metadata_research_priority_not_alpha_return_prediction"
)

RESEARCH_THEME_KEYWORDS = {
    "analyst_estimates": (
        "analyst",
        "estimate",
        "revision",
        "consensus",
        "recommendation",
        "target price",
        "forecast",
    ),
    "earnings": (
        "earnings",
        "eps",
        "surprise",
        "guidance",
    ),
    "fundamental_quality": (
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
    ),
    "valuation": (
        "valuation",
        "value",
        "pe ratio",
        "price to",
        "multiple",
        "discount",
    ),
    "predictive_models": (
        "model",
        "predictive",
        "prediction",
        "machine learning",
        "ai",
        "score",
        "signal",
    ),
    "price_volume": (
        "price",
        "volume",
        "return",
        "momentum",
        "reversal",
        "technical",
        "volatility",
    ),
    "risk": (
        "risk",
        "volatility",
        "beta",
        "drawdown",
    ),
    "sentiment": (
        "sentiment",
        "opinion",
        "mood",
    ),
    "news": (
        "news",
        "headline",
        "article",
    ),
    "liquidity": (
        "liquidity",
        "turnover",
        "volume",
        "spread",
    ),
    "insiders_institutions": (
        "insider",
        "institution",
        "holding",
        "ownership",
    ),
    "macro": (
        "macro",
        "inflation",
        "interest rate",
        "gdp",
        "economic",
    ),
}

QUERY_STOPWORDS = {
    "find",
    "field",
    "fields",
    "with",
    "high",
    "the",
    "and",
    "for",
    "data",
    "related",
    "show",
    "me",
    "list",
}

METADATA_CHECKLIST = (
    "id",
    "dataset_id",
    "dataset_name",
    "category",
    "subcategory",
    "type",
    "description",
    "coverage",
    "date_coverage",
    "date_created",
)


def _clamp(value, lower=0.0, upper=1.0):
    return max(lower, min(upper, value))


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _searchable_text(field):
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


def _query_tokens(query):
    if not query:
        return []

    tokens = re.findall(r"[a-z0-9_]+", query.lower())
    return [
        token
        for token in tokens
        if token not in QUERY_STOPWORDS and len(token) > 1
    ]


def score_field(
    field,
    region="CHN",
    universe="TOP2000U",
    delay=1,
):
    """Return component scores, explanations and combined priority."""
    present = 0
    missing = []

    for key in METADATA_CHECKLIST:
        value = field.get(key)

        if key == "description":
            ok = isinstance(value, str) and len(value.strip()) >= 10
        else:
            ok = value is not None and value != ""

        if ok:
            present += 1
        else:
            missing.append(key)

    metadata_quality = present / len(METADATA_CHECKLIST)

    searchable = _searchable_text(field)
    matched_themes = []
    matched_keywords = []

    for theme, keywords in RESEARCH_THEME_KEYWORDS.items():
        hits = [keyword for keyword in keywords if keyword in searchable]

        if hits:
            matched_themes.append(theme)
            matched_keywords.extend(hits[:2])

    if matched_themes:
        relevance = _clamp(0.35 + 0.25 * len(matched_themes))
    else:
        relevance = 0.20

    coverage_parts = [
        _clamp(value)
        for value in (
            _number(field.get("coverage")),
            _number(field.get("date_coverage")),
        )
        if value is not None
    ]
    coverage_score = (
        sum(coverage_parts) / len(coverage_parts)
        if coverage_parts
        else 0.0
    )

    observations = field.get("compatibility", [])
    exact_with_evidence = False
    exact_without_evidence = False
    other_config = False

    for observation in observations:
        if not isinstance(observation, dict):
            continue

        same_config = (
            observation.get("region") == region
            and observation.get("universe") == universe
            and observation.get("delay") == delay
        )

        if same_config and observation.get("evidence"):
            exact_with_evidence = True
        elif same_config:
            exact_without_evidence = True
        else:
            other_config = True

    if exact_with_evidence:
        compatibility = 1.0
        compatibility_note = (
            f"Explicit field-level {region} {universe} D{delay} "
            "observation with evidence."
        )
    elif exact_without_evidence:
        compatibility = 0.5
        compatibility_note = (
            f"Explicit field-level {region} {universe} D{delay} "
            "observation without evidence field."
        )
    elif other_config:
        compatibility = 0.2
        compatibility_note = (
            "Only other configuration observations exist; "
            f"{region} {universe} D{delay} is unverified for this field."
        )
    else:
        compatibility = 0.0
        compatibility_note = "No field-level compatibility observation."

    underutilized = 1.0 if field.get("underutilized") else 0.0
    alpha_count = _number(field.get("alpha_count"))
    user_count = _number(field.get("user_count"))

    alpha_component = (
        1.0 - _clamp(math.log1p(max(alpha_count, 0.0)) / math.log1p(1000.0))
        if alpha_count is not None
        else 0.5
    )
    user_component = (
        1.0 - _clamp(math.log1p(max(user_count, 0.0)) / math.log1p(500.0))
        if user_count is not None
        else 0.5
    )

    exploration_priority = _clamp(
        0.5 * underutilized
        + 0.25 * alpha_component
        + 0.25 * user_component
    )

    components = {
        "metadata_quality": round(metadata_quality, 4),
        "research_relevance": round(relevance, 4),
        "coverage": round(coverage_score, 4),
        "compatibility_evidence": round(compatibility, 4),
        "exploration_priority": round(exploration_priority, 4),
    }

    total = sum(
        components[key] * SCORE_WEIGHTS[key]
        for key in SCORE_WEIGHTS
    )

    explanations = {
        "metadata_quality": (
            f"{present}/{len(METADATA_CHECKLIST)} metadata checklist "
            "items present."
            + (f" Missing: {', '.join(missing)}." if missing else "")
        ),
        "research_relevance": (
            "Matched research themes: "
            + (", ".join(matched_themes) if matched_themes else "none")
            + "."
        ),
        "coverage": (
            "Average of coverage and date_coverage values "
            f"({field.get('coverage')}, {field.get('date_coverage')})."
            " Coverage measures data density, not profitability."
        ),
        "compatibility_evidence": compatibility_note,
        "exploration_priority": (
            "Underutilized flag and low usage metadata "
            f"(userCount={field.get('user_count')}, "
            f"alphaCount={field.get('alpha_count')}). "
            "Usage is not alpha performance."
        ),
    }

    return {
        "total_score": round(total, 4),
        "score_components": components,
        "score_weights": dict(SCORE_WEIGHTS),
        "component_explanations": explanations,
        "matched_themes": matched_themes,
        "matched_keywords": sorted(set(matched_keywords)),
        "metadata_missing": missing,
        "score_semantics": SCORE_SEMANTICS,
    }


def scout_fields(
    field_catalogue,
    region="CHN",
    universe="TOP2000U",
    delay=1,
    query=None,
    category=None,
    subcategory=None,
    dataset_id=None,
    field_type=None,
    underutilized_only=False,
    min_coverage=None,
    verified_only=False,
    min_score=None,
    limit=None,
):
    """Filter and rank fields with transparent explanations."""
    tokens = _query_tokens(query)
    results = []
    total_fields = len(field_catalogue.get("fields", []))

    for field in field_catalogue.get("fields", []):
        if category and str(field.get("category") or "").lower() != (
            category.lower()
        ):
            continue

        if subcategory and str(
            field.get("subcategory") or ""
        ).lower() != subcategory.lower():
            continue

        if dataset_id and field.get("dataset_id") != dataset_id:
            continue

        if field_type and str(field.get("type") or "").upper() != (
            field_type.upper()
        ):
            continue

        if underutilized_only and not field.get("underutilized"):
            continue

        if min_coverage is not None:
            coverage = _number(field.get("coverage"))

            if coverage is None or coverage < min_coverage:
                continue

        if tokens:
            searchable = _searchable_text(field)
            if not all(token in searchable for token in tokens):
                continue

        scored = score_field(field, region, universe, delay)

        if verified_only and scored["score_components"][
            "compatibility_evidence"
        ] < 1.0:
            continue

        if min_score is not None and scored["total_score"] < min_score:
            continue

        results.append({
            "field_id": field.get("id"),
            "dataset_id": field.get("dataset_id"),
            "dataset_name": field.get("dataset_name"),
            "category": field.get("category"),
            "subcategory": field.get("subcategory"),
            "type": field.get("type"),
            "description": field.get("description"),
            "coverage": field.get("coverage"),
            "date_coverage": field.get("date_coverage"),
            "user_count": field.get("user_count"),
            "alpha_count": field.get("alpha_count"),
            "underutilized": field.get("underutilized"),
            "themes": field.get("themes", []),
            "compatibility": field.get("compatibility", []),
            "total_score": scored["total_score"],
            "score_components": scored["score_components"],
            "component_explanations": scored[
                "component_explanations"
            ],
            "matched_themes": scored["matched_themes"],
            "matched_keywords": scored["matched_keywords"],
            "score_semantics": scored["score_semantics"],
        })

    results.sort(
        key=lambda item: (
            -item["total_score"],
            -item["score_components"]["research_relevance"],
            str(item["field_id"]),
        )
    )

    if limit is not None:
        results = results[:limit]

    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "profile": {
            "region": region,
            "universe": universe,
            "delay": delay,
        },
        "query": {
            "query": query,
            "query_tokens": tokens,
            "category": category,
            "subcategory": subcategory,
            "dataset_id": dataset_id,
            "field_type": field_type,
            "underutilized_only": underutilized_only,
            "min_coverage": min_coverage,
            "verified_only": verified_only,
            "min_score": min_score,
            "limit": limit,
        },
        "score_weights": dict(SCORE_WEIGHTS),
        "score_semantics": SCORE_SEMANTICS,
        "disclaimer": (
            "Scores rank metadata quality, research relevance, coverage "
            "and observed compatibility. They are not alpha return "
            "predictions or performance evidence."
        ),
        "total_fields_scanned": total_fields,
        "field_count": len(results),
        "fields": results,
    }


def save_scout_results(report, path):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".json.tmp")

    with temporary.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
        file.write("\n")

    temporary.replace(destination)
    return destination


def load_scout_results(path):
    with Path(path).open(encoding="utf-8") as file:
        return json.load(file)
