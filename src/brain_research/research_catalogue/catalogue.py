
"""Unified research catalogue integrating datasets, fields and relationships."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json

from brain_research.dataset_intelligence.datasets import (
    search_datasets,
    validate_catalogue as validate_datasets,
)

from brain_research.field_intelligence.fields import (
    search_fields,
    validate_catalogue as validate_fields,
)

from brain_research.relationship_intelligence.relationships import (
    build_relationship_catalogue,
    search_relationships,
    validate_relationship_catalogue,
)


ROOT = Path(__file__).resolve().parents[3]

CATALOGUE_PATH = (
    ROOT / "knowledge" / "research_catalogue" / "unified_catalogue.json"
)


def build_catalogue(
    dataset_catalogue: dict,
    field_catalogue: dict,
    category_catalogue: dict | None = None,
    platform_compatibility: dict | None = None,
    dataset_priority: dict | None = None,
) -> dict:
    """Build a unified catalogue from existing local catalogues."""

    datasets = deepcopy(dataset_catalogue)
    fields = deepcopy(field_catalogue)

    relationships = build_relationship_catalogue(
        datasets,
        fields,
    )

    catalogue = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "datasets": datasets,
        "fields": fields,
        "relationships": relationships,
    }

    if category_catalogue is not None:
        catalogue["categories"] = deepcopy(category_catalogue)

    if platform_compatibility is not None:
        catalogue["platform_compatibility"] = deepcopy(
            platform_compatibility
        )

    if dataset_priority is not None:
        catalogue["dataset_priority"] = deepcopy(dataset_priority)

    catalogue["quality"] = inspect_quality(catalogue)

    return catalogue


def inspect_quality(catalogue: dict) -> dict:
    """Identify incomplete metadata, conflicts and orphan fields."""

    datasets = catalogue.get("datasets", {}).get("datasets", [])
    fields = catalogue.get("fields", {}).get("fields", [])
    relationships = catalogue.get("relationships", {})

    missing_dataset_metadata = []
    dataset_conflicts = []
    missing_field_metadata = []
    field_conflicts = []
    duplicate_fields = []
    duplicate_datasets = []
    unverified_compatibility = []
    incomplete_configurations = []
    orphan_fields = deepcopy(
        relationships.get("orphan_fields", [])
    )

    seen_dataset_ids = set()

    for dataset in datasets:
        dataset_id = dataset.get("id")

        if dataset_id in seen_dataset_ids:
            duplicate_datasets.append(dataset_id)
        else:
            seen_dataset_ids.add(dataset_id)

        missing = [
            key for key in ("name", "category", "description")
            if not dataset.get(key)
        ]

        if missing:
            missing_dataset_metadata.append({
                "dataset_id": dataset_id,
                "missing": missing,
            })

        if dataset.get("metadata_conflicts"):
            dataset_conflicts.append({
                "dataset_id": dataset_id,
                "conflicts": deepcopy(
                    dataset["metadata_conflicts"]
                ),
            })

        observations = dataset.get("compatibility", [])

        if isinstance(observations, dict):
            observations = [observations]

        for observation in observations:
            if not isinstance(observation, dict):
                continue

            if not all(
                observation.get(key) is not None
                for key in ("region", "universe", "delay")
            ):
                incomplete_configurations.append({
                    "subject_type": "dataset",
                    "subject_id": dataset_id,
                    "observation": deepcopy(observation),
                })

            if not observation.get("evidence"):
                unverified_compatibility.append({
                    "subject_type": "dataset",
                    "subject_id": dataset_id,
                    "observation": deepcopy(observation),
                })

    seen_field_ids = set()

    for field in fields:
        field_id = field.get("id")

        if field_id in seen_field_ids:
            duplicate_fields.append(field_id)
        else:
            seen_field_ids.add(field_id)

        missing = [
            key for key in ("name", "category", "type", "description")
            if not field.get(key)
        ]

        if missing:
            missing_field_metadata.append({
                "field_id": field_id,
                "missing": missing,
            })

        if field.get("metadata_conflicts"):
            field_conflicts.append({
                "field_id": field_id,
                "conflicts": deepcopy(field["metadata_conflicts"]),
            })

        for observation in field.get("compatibility", []):
            if not isinstance(observation, dict):
                continue

            if not all(
                observation.get(key) is not None
                for key in ("region", "universe", "delay")
            ):
                incomplete_configurations.append({
                    "subject_type": "field",
                    "subject_id": field_id,
                    "observation": deepcopy(observation),
                })

            if not observation.get("evidence"):
                unverified_compatibility.append({
                    "subject_type": "field",
                    "subject_id": field_id,
                    "observation": deepcopy(observation),
                })

    return {
        "missing_dataset_metadata": missing_dataset_metadata,
        "dataset_metadata_conflicts": dataset_conflicts,
        "missing_field_metadata": missing_field_metadata,
        "field_metadata_conflicts": field_conflicts,
        "duplicate_datasets": duplicate_datasets,
        "duplicate_fields": duplicate_fields,
        "missing_field_descriptions": [
            item["field_id"]
            for item in missing_field_metadata
            if "description" in item["missing"]
        ],
        "unverified_compatibility": unverified_compatibility,
        "incomplete_configurations": incomplete_configurations,
        "orphan_fields": orphan_fields,
        "counts": {
            "datasets": len(datasets),
            "fields": len(fields),
            "relationships": relationships.get(
                "relationship_count", 0
            ),
            "orphan_fields": len(orphan_fields),
            "incomplete_datasets": len(
                missing_dataset_metadata
            ),
            "incomplete_fields": len(
                missing_field_metadata
            ),
            "dataset_metadata_conflicts": len(dataset_conflicts),
            "field_metadata_conflicts": len(field_conflicts),
            "duplicate_datasets": len(duplicate_datasets),
            "duplicate_fields": len(duplicate_fields),
            "missing_field_descriptions": sum(
                1
                for item in missing_field_metadata
                if "description" in item["missing"]
            ),
            "unverified_compatibility": len(
                unverified_compatibility
            ),
            "incomplete_configurations": len(
                incomplete_configurations
            ),
        },
    }


def _matches_optional_filters(
    field: dict,
    subcategory: str | None,
    field_type: str | None,
    min_coverage: float | None,
) -> bool:
    if subcategory:
        value = str(field.get("subcategory") or "").lower()
        if value != subcategory.lower():
            return False

    if field_type:
        value = str(field.get("type") or "").upper()
        if value != field_type.upper():
            return False

    if min_coverage is not None:
        coverage = field.get("coverage")

        if not isinstance(coverage, (int, float)) or isinstance(
            coverage, bool
        ):
            return False

        if coverage < min_coverage:
            return False

    return True


def search_catalogue(
    catalogue: dict,
    query: str | None = None,
    category: str | None = None,
    dataset_id: str | None = None,
    region: str | None = None,
    universe: str | None = None,
    delay: int | None = None,
    subcategory: str | None = None,
    field_type: str | None = None,
    min_coverage: float | None = None,
) -> dict:
    """
    Search datasets, fields and relationships together.

    Dataset filters use dataset observations.
    Field and relationship filters use field-level observations.
    """

    dataset_results = search_datasets(
        catalogue.get("datasets", {}),
        keyword=query,
        category=category,
        region=region,
        universe=universe,
    )

    if subcategory:
        dataset_results = [
            dataset for dataset in dataset_results
            if str(dataset.get("subcategory") or "").lower()
            == subcategory.lower()
        ]

    field_results = search_fields(
        catalogue.get("fields", {}),
        query=query,
        dataset_id=dataset_id,
        category=category,
        region=region,
        universe=universe,
        delay=delay,
    )

    attribute_filters_used = any(
        value is not None
        for value in (subcategory, field_type, min_coverage)
    )

    if attribute_filters_used:
        field_results = [
            field for field in field_results
            if _matches_optional_filters(
                field, subcategory, field_type, min_coverage
            )
        ]

    relationship_results = search_relationships(
        catalogue.get("relationships", {}),
        query=query,
        dataset_id=dataset_id,
        category=category,
        region=region,
        universe=universe,
        delay=delay,
    )

    if attribute_filters_used:
        allowed_field_ids = {
            field.get("id") for field in field_results
        }
        relationship_results = [
            relationship
            for relationship in relationship_results
            if relationship.get("field_id") in allowed_field_ids
        ]

    if delay is not None:
        # Dataset search currently has no delay argument.
        # Apply delay against the same observed configuration.
        dataset_results = [
            dataset for dataset in dataset_results
            if any(
                observation.get("delay") == delay
                and (not region or observation.get("region") == region)
                and (
                    not universe
                    or observation.get("universe") == universe
                )
                for observation in (
                    dataset.get("compatibility", [])
                    if isinstance(dataset.get("compatibility"), list)
                    else [dataset.get("compatibility")]
                )
            )
        ]

    return {
        "query": {
            "query": query,
            "category": category,
            "subcategory": subcategory,
            "dataset_id": dataset_id,
            "region": region,
            "universe": universe,
            "delay": delay,
            "field_type": field_type,
            "min_coverage": min_coverage,
        },
        "datasets": dataset_results,
        "fields": field_results,
        "relationships": relationship_results,
        "counts": {
            "datasets": len(dataset_results),
            "fields": len(field_results),
            "relationships": len(relationship_results),
        },
    }


def dataset_field_navigation(catalogue: dict, dataset_id: str) -> dict:
    """Return dataset metadata, linked fields and evidence for one dataset."""
    datasets = catalogue.get("datasets", {}).get("datasets", [])
    fields = catalogue.get("fields", {}).get("fields", [])
    relationships = catalogue.get("relationships", {})

    dataset = next(
        (item for item in datasets if item.get("id") == dataset_id),
        None,
    )

    linked_fields = [
        field for field in fields
        if field.get("dataset_id") == dataset_id
    ]

    linked_relationships = [
        item for item in relationships.get("relationships", [])
        if item.get("dataset_id") == dataset_id
    ]

    return {
        "dataset_id": dataset_id,
        "dataset": dataset,
        "field_count": len(linked_fields),
        "fields": linked_fields,
        "relationships": linked_relationships,
        "dataset_compatibility_evidence": deepcopy(
            (dataset or {}).get("compatibility", [])
        ),
        "field_compatibility_evidence": [
            {
                "field_id": field.get("id"),
                "compatibility": deepcopy(
                    field.get("compatibility", [])
                ),
            }
            for field in linked_fields
        ],
    }


def compatibility_evidence_report(catalogue: dict) -> dict:
    """Summarize observed compatibility evidence for datasets and fields."""
    datasets = catalogue.get("datasets", {}).get("datasets", [])
    fields = catalogue.get("fields", {}).get("fields", [])
    summary = {}
    unverified = []

    def record(kind, subject_id, observation):
        key = (
            f"{observation.get('region')}_"
            f"{observation.get('universe')}_"
            f"D{observation.get('delay')}"
        )
        entry = summary.setdefault(
            key, {"datasets": 0, "fields": 0}
        )
        entry[kind] += 1

        if not observation.get("evidence"):
            unverified.append({
                "subject_type": kind,
                "subject_id": subject_id,
                "observation": deepcopy(observation),
            })

    for dataset in datasets:
        observations = dataset.get("compatibility", [])

        if isinstance(observations, dict):
            observations = [observations]

        for observation in observations:
            if isinstance(observation, dict):
                record("datasets", dataset.get("id"), observation)

    for field in fields:
        for observation in field.get("compatibility", []):
            if isinstance(observation, dict):
                record("fields", field.get("id"), observation)

    return {
        "configuration_summary": summary,
        "unverified_observations": unverified,
        "note": (
            "Dataset and field compatibility are separate evidence sources."
        ),
    }


def validate_catalogue(catalogue: dict) -> list[str]:
    """Validate each component of the unified catalogue."""

    if not isinstance(catalogue, dict):
        return ["Unified catalogue must be a dictionary."]

    errors = []

    datasets = catalogue.get("datasets")
    fields = catalogue.get("fields")
    relationships = catalogue.get("relationships")

    if not isinstance(datasets, dict):
        return ["Unified catalogue has no valid datasets section."]

    if not isinstance(fields, dict):
        return ["Unified catalogue has no valid fields section."]

    if not isinstance(relationships, dict):
        return ["Unified catalogue has no valid relationships section."]

    errors.extend(
        f"Dataset catalogue: {error}"
        for error in validate_datasets(datasets)
    )

    errors.extend(
        f"Field catalogue: {error}"
        for error in validate_fields(fields)
    )

    errors.extend(
        f"Relationship catalogue: {error}"
        for error in validate_relationship_catalogue(relationships)
    )

    return errors


def save_catalogue(
    catalogue: dict,
    path: str | Path = CATALOGUE_PATH,
) -> Path:
    """Save the unified catalogue as JSON."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    destination.write_text(
        json.dumps(catalogue, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    return destination


def load_catalogue(
    path: str | Path = CATALOGUE_PATH,
) -> dict:
    """Load a previously saved unified catalogue."""

    source = Path(path)

    with source.open("r", encoding="utf-8") as file:
        return json.load(file)
