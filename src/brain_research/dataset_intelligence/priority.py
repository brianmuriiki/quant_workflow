"""Transparent dataset research priority scoring.

Priority scores describe research relevance and metadata quality. They are
explicitly NOT alpha performance predictions. Platform ``valueScore`` values
are preserved as metadata only and never used as a performance signal.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

PRIORITY_CATEGORIES = [
    "Analyst estimates",
    "Fundamental data",
    "Valuation",
    "Earnings",
    "Model and predictive data",
    "Price and volume",
    "Risk",
    "Sentiment",
    "Institutions",
    "Insiders",
    "News",
    "Macro",
]

CATEGORY_KEYWORDS = {
    "Analyst estimates": (
        "analyst",
        "estimate",
        "revision",
        "consensus",
    ),
    "Fundamental data": (
        "fundamental",
        "financial statement",
        "balance sheet",
        "income statement",
        "cash flow",
    ),
    "Valuation": (
        "valuation",
        "value",
        "pe ratio",
        "book value",
        "multiple",
    ),
    "Earnings": (
        "earnings",
        "eps",
        "surprise",
        "guidance",
    ),
    "Model and predictive data": (
        "model",
        "predictive",
        "prediction",
        "machine learning",
        "ai/ml",
        "score",
        "signal",
    ),
    "Price and volume": (
        "price",
        "volume",
        "technical",
        "momentum",
        "reversal",
    ),
    "Risk": (
        "risk",
        "volatility",
        "beta",
    ),
    "Sentiment": (
        "sentiment",
        "opinion",
        "mood",
    ),
    "Institutions": (
        "institution",
        "holding",
        "fund",
    ),
    "Insiders": (
        "insider",
        "insider",
    ),
    "News": (
        "news",
        "headline",
        "event",
    ),
    "Macro": (
        "macro",
        "economic",
        "country",
        "inflation",
        "interest rate",
    ),
}

WEIGHTS = {
    "research_relevance": 0.30,
    "metadata_completeness": 0.15,
    "coverage": 0.15,
    "field_catalogue_size": 0.15,
    "configuration_compatibility": 0.15,
    "exploration_gap": 0.10,
}


def _clamp(value, lower=0.0, upper=1.0):
    return max(lower, min(upper, value))


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def classify_dataset_priority(dataset):
    """Assign the dataset to the first matching research priority bucket."""
    category = str(dataset.get("category") or "").lower()
    subcategory = str(dataset.get("subcategory") or "").lower()
    name = str(dataset.get("name") or "").lower()
    description = str(dataset.get("description") or "").lower()
    dataset_id = str(dataset.get("id") or "").lower()

    # Category/subcategory metadata takes precedence over descriptive text.
    for rank, bucket in enumerate(PRIORITY_CATEGORIES, start=1):
        keywords = CATEGORY_KEYWORDS[bucket]

        for keyword in keywords:
            if keyword in subcategory or keyword in category:
                return {
                    "rank": rank,
                    "category_bucket": bucket,
                    "matched_keyword": keyword,
                    "matched_field": "category",
                }

    # Descriptive fields carry a lower-confidence match only when no
    # category/subcategory keyword matched in any bucket.
    haystack = f"{name} {description} {dataset_id}"

    for rank, bucket in enumerate(PRIORITY_CATEGORIES, start=1):
        keywords = CATEGORY_KEYWORDS[bucket]

        for keyword in keywords:
            if keyword in haystack:
                return {
                    "rank": rank,
                    "category_bucket": bucket,
                    "matched_keyword": keyword,
                    "matched_field": "description",
                    "note": (
                        "Matched via dataset name/description, "
                        "lower confidence than category metadata."
                    ),
                }

    return {
        "rank": len(PRIORITY_CATEGORIES) + 1,
        "category_bucket": "Other / unclassified",
        "matched_keyword": None,
        "matched_field": None,
    }


def _compatibility_observations(dataset):
    observations = dataset.get("compatibility", [])

    if isinstance(observations, dict):
        return [observations]

    return observations or []


def score_dataset(
    dataset,
    field_counts_by_dataset,
    region,
    universe,
    delay,
):
    """Return a transparent priority breakdown for one dataset."""
    classification = classify_dataset_priority(dataset)

    rank = classification["rank"]

    if rank <= len(PRIORITY_CATEGORIES):
        relevance = 1.0 - (rank - 1) * (0.55 / 11)
    else:
        relevance = 0.30

    relevance = _clamp(relevance)

    metadata_fields = [
        "name",
        "description",
        "category",
        "subcategory",
        "field_count",
        "coverage",
        "date_coverage",
        "date_updated",
        "dataset_type",
        "category_id",
    ]
    present = 0
    missing = []

    for key in metadata_fields:
        value = dataset.get(key)
        if value is not None and value != "":
            present += 1
        else:
            missing.append(key)

    metadata_completeness = present / len(metadata_fields)

    coverage_value = _number(dataset.get("coverage"))
    date_coverage_value = _number(dataset.get("date_coverage"))
    coverage_parts = [
        _clamp(value)
        for value in (coverage_value, date_coverage_value)
        if value is not None
    ]
    coverage_score = (
        sum(coverage_parts) / len(coverage_parts)
        if coverage_parts
        else 0.0
    )

    field_count = _number(dataset.get("field_count")) or 0.0
    field_catalogue_size_score = _clamp(
        math.log1p(max(field_count, 0.0)) / math.log1p(500.0)
    )

    observations = _compatibility_observations(dataset)
    target_match = any(
        obs.get("region") == region
        and obs.get("universe") == universe
        and obs.get("delay") == delay
        and obs.get("evidence")
        for obs in observations
        if isinstance(obs, dict)
    )
    configuration_compatibility = 1.0 if target_match else 0.0

    underutilized = bool(dataset.get("underutilized"))
    alpha_count = _number(dataset.get("alpha_count"))
    usage_factor = (
        1.0 - _clamp(math.log1p(max(alpha_count, 0.0)) / math.log1p(1000.0))
        if alpha_count is not None
        else 0.5
    )
    exploration_gap = _clamp(
        0.6 * (1.0 if underutilized else 0.0) + 0.4 * usage_factor
    )

    components = {
        "research_relevance": round(relevance, 4),
        "metadata_completeness": round(metadata_completeness, 4),
        "coverage": round(coverage_score, 4),
        "field_catalogue_size": round(field_catalogue_size_score, 4),
        "configuration_compatibility": round(
            configuration_compatibility, 4
        ),
        "exploration_gap": round(exploration_gap, 4),
    }

    total = sum(
        components[key] * WEIGHTS[key] for key in WEIGHTS
    )

    explanations = {
        "research_relevance": (
            f"Bucket '{classification['category_bucket']}' "
            f"(priority rank {rank}) matched via "
            f"{classification['matched_field']} "
            f"'{classification['matched_keyword']}'."
            if classification["matched_keyword"]
            else (
                "No configured research category keyword matched; "
                "assigned the lowest relevance bucket."
            )
        ),
        "metadata_completeness": (
            f"{present}/{len(metadata_fields)} key dataset metadata "
            f"fields present."
            + (f" Missing: {', '.join(missing)}." if missing else "")
        ),
        "coverage": (
            f"Average of available coverage/dateCoverage values "
            f"({coverage_value}, {date_coverage_value})."
        ),
        "field_catalogue_size": (
            f"Declared fieldCount={int(field_count)}; log-scaled "
            "against a 500-field reference. This is size, not quality."
        ),
        "configuration_compatibility": (
            f"Observed dataset compatibility for {region} {universe} "
            f"D{delay}: {target_match}. Dataset compatibility is "
            "dataset-level evidence only and is not inherited by fields."
        ),
        "exploration_gap": (
            "Metadata usage signal from underutilized flag and "
            f"alphaCount={alpha_count}. This is NOT alpha performance."
        ),
    }

    catalogued = field_counts_by_dataset.get(dataset.get("id"), 0)
    declared = int(field_count)

    if declared <= 0:
        ingestion_status = "unknown_declared_count"
    elif catalogued >= declared:
        ingestion_status = "catalogued_count_matches_declared"
    elif catalogued > 0:
        ingestion_status = "partial"
    else:
        ingestion_status = "not_ingested"

    rationale_parts = [
        classification["category_bucket"],
        f"rank={rank}",
        f"declared_fields={declared}",
        f"catalogued_fields={catalogued}",
        f"target_config_observed={target_match}",
    ]

    return {
        "total_priority_score": round(total, 4),
        "priority_rank": None,
        "category_bucket": classification["category_bucket"],
        "category_priority_rank": rank,
        "category_match": classification,
        "score_components": components,
        "score_weights": dict(WEIGHTS),
        "component_explanations": explanations,
        "rationale": "; ".join(rationale_parts),
        "declared_field_count": declared,
        "catalogued_field_count": catalogued,
        "ingestion_status": ingestion_status,
        "catalogued_count_is_proxy_only": True,
        "update_frequency_available": False,
        "platform_value_score_metadata_only": dataset.get(
            "value_score"
        ),
        "score_semantics": (
            "research_priority_score_not_alpha_performance"
        ),
    }


def build_priority_report(
    dataset_catalogue,
    field_catalogue,
    region,
    universe,
    delay,
):
    """Rank datasets using transparent research priority components."""
    datasets = dataset_catalogue.get("datasets", [])
    fields = field_catalogue.get("fields", [])

    field_counts_by_dataset = {}

    for field in fields:
        dataset_id = field.get("dataset_id")

        if dataset_id:
            key = str(dataset_id)
            field_counts_by_dataset[key] = (
                field_counts_by_dataset.get(key, 0) + 1
            )

    scored = []

    for dataset in datasets:
        if not isinstance(dataset, dict) or not dataset.get("id"):
            continue

        dataset_id = str(dataset["id"])
        entry = score_dataset(
            dataset,
            field_counts_by_dataset,
            region,
            universe,
            delay,
        )

        entry["dataset_id"] = dataset_id
        entry["name"] = dataset.get("name")
        entry["category"] = dataset.get("category")
        entry["subcategory"] = dataset.get("subcategory")
        entry["field_count"] = dataset.get("field_count")
        entry["observed_compatibility"] = _compatibility_observations(
            dataset
        )
        scored.append(entry)

    scored.sort(
        key=lambda item: (
            -item["total_priority_score"],
            item["category_priority_rank"],
            item["dataset_id"],
        )
    )

    for index, entry in enumerate(scored, start=1):
        entry["priority_rank"] = index

    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "profile": {
            "region": region,
            "universe": universe,
            "delay": delay,
        },
        "category_order": list(PRIORITY_CATEGORIES),
        "score_weights": dict(WEIGHTS),
        "score_semantics": (
            "research_priority_score_not_alpha_performance"
        ),
        "notes": [
            "Scores prioritize research attention and metadata quality.",
            "They are not predicted alpha returns or performance evidence.",
            "Platform valueScore is retained as metadata only.",
            "Update frequency is not present in dataset metadata and is "
            "not scored.",
            "Dataset compatibility is not copied to fields.",
        ],
        "dataset_count": len(scored),
        "datasets": scored,
    }


def save_priority_report(report, path):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".json.tmp")

    with temporary.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
        file.write("\n")

    temporary.replace(destination)
    return destination


def load_priority_report(path):
    with Path(path).open(encoding="utf-8") as file:
        return json.load(file)
