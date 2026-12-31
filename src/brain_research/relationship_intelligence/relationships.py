
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
from typing import Any


def build_relationship_catalogue(
    dataset_catalogue: dict,
    field_catalogue: dict,
) -> dict:
    """
    Connect fields to datasets using dataset IDs.

    Dataset compatibility is deliberately not copied into fields.
    Field compatibility must come from field-level evidence.
    """
    datasets = dataset_catalogue.get("datasets", [])
    fields = field_catalogue.get("fields", [])

    dataset_index = {
        dataset["id"]: dataset
        for dataset in datasets
        if isinstance(dataset, dict) and dataset.get("id")
    }

    relationships = []
    orphan_fields = []
    dataset_field_counts = {
        dataset_id: 0 for dataset_id in dataset_index
    }

    for field in fields:
        dataset_id = field.get("dataset_id")
        dataset = dataset_index.get(dataset_id)

        if dataset is None:
            orphan_fields.append({
                "field_id": field.get("id"),
                "dataset_id": dataset_id,
                "reason": "Referenced dataset was not found.",
            })
            continue

        dataset_field_counts[dataset_id] += 1

        relationships.append({
            "field_id": field.get("id"),
            "field_name": field.get("name"),
            "dataset_id": dataset_id,
            "dataset_name": dataset.get("name"),
            "field_category": field.get("category"),
            "dataset_category": dataset.get("category"),
            "field_type": field.get("type"),
            "field_description": field.get("description"),
            "field_compatibility": deepcopy(
                field.get("compatibility", [])
            ),
            "field_evidence": field.get("evidence"),
        })

    dataset_summaries = []

    for dataset_id, dataset in dataset_index.items():
        dataset_summaries.append({
            "dataset_id": dataset_id,
            "dataset_name": dataset.get("name"),
            "dataset_category": dataset.get("category"),
            "catalogued_field_count": dataset_field_counts[dataset_id],
            "declared_field_count": dataset.get("field_count"),
            "dataset_compatibility": deepcopy(
                dataset.get("compatibility", [])
            ),
        })

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_count": len(dataset_index),
        "field_count": len(fields),
        "relationship_count": len(relationships),
        "orphan_field_count": len(orphan_fields),
        "relationships": relationships,
        "orphan_fields": orphan_fields,
        "dataset_summaries": dataset_summaries,
    }


def search_relationships(
    catalogue: dict,
    query: str | None = None,
    dataset_id: str | None = None,
    category: str | None = None,
    region: str | None = None,
    universe: str | None = None,
    delay: int | None = None,
) -> list[dict]:
    """Search linked dataset-field records."""
    results = []

    for relationship in catalogue.get("relationships", []):
        if dataset_id and relationship.get("dataset_id") != dataset_id:
            continue

        if category:
            field_category = (
                relationship.get("field_category") or ""
            ).lower()
            dataset_category = (
                relationship.get("dataset_category") or ""
            ).lower()

            if category.lower() not in (
                field_category,
                dataset_category,
            ):
                continue

        if query:
            searchable = " ".join(
                str(relationship.get(key) or "")
                for key in (
                    "field_id",
                    "field_name",
                    "field_description",
                    "dataset_id",
                    "dataset_name",
                )
            ).lower()

            if query.lower() not in searchable:
                continue

        if region or universe or delay is not None:
            matched = False

            for observation in relationship.get(
                "field_compatibility", []
            ):
                if region and observation.get("region") != region:
                    continue
                if universe and observation.get("universe") != universe:
                    continue
                if delay is not None and observation.get("delay") != delay:
                    continue

                matched = True
                break

            if not matched:
                continue

        results.append(relationship)

    return results


def validate_relationship_catalogue(catalogue: dict) -> list[str]:
    """Validate the combined catalogue."""
    errors = []

    relationships = catalogue.get("relationships")
    orphan_fields = catalogue.get("orphan_fields")

    if not isinstance(relationships, list):
        return ["relationships must be a list."]

    if not isinstance(orphan_fields, list):
        errors.append("orphan_fields must be a list.")

    seen = set()

    for relationship in relationships:
        field_id = relationship.get("field_id")
        dataset_id = relationship.get("dataset_id")

        if not field_id:
            errors.append("Relationship has no field ID.")
        elif field_id in seen:
            errors.append(f"Duplicate relationship for field: {field_id}")
        else:
            seen.add(field_id)

        if not dataset_id:
            errors.append(
                f"Relationship {field_id} has no dataset ID."
            )

        if not isinstance(
            relationship.get("field_compatibility", []), list
        ):
            errors.append(
                f"Relationship {field_id} has invalid compatibility."
            )

    if catalogue.get("relationship_count") != len(relationships):
        errors.append("relationship_count does not match relationships.")

    return errors


def save_relationship_catalogue(
    catalogue: dict,
    path: str | Path,
) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    with destination.open("w", encoding="utf-8") as file:
        json.dump(catalogue, file, indent=2, ensure_ascii=False)

    return destination


def load_relationship_catalogue(path: str | Path) -> dict:
    with Path(path).open("r", encoding="utf-8") as file:
        return json.load(file)
