
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
from typing import Any


CATALOGUE_VERSION = 1


def _first(record: dict, *keys: str) -> Any:
    """Return the first non-empty value from supported key aliases."""
    for key in keys:
        value = record.get(key)
        if value is not None and value != "":
            return value
    return None



def normalize_field(
    source_record: dict,
    compatibility: dict | None = None,
    evidence: str = "synthetic",
) -> dict:
    """
    Normalize a field record.

    Supports the verified BRAIN /data-fields response schema
    and the earlier synthetic test schema.
    """
    field_id = _first(source_record, "id", "field_id", "fieldId")

    dataset = source_record.get("dataset")
    if isinstance(dataset, dict):
        dataset_id = dataset.get("id")
        dataset_name = dataset.get("name")
    else:
        dataset_id = _first(source_record, "dataset_id", "datasetId")
        dataset_name = None

    if not dataset_id:
        dataset_id = _first(source_record, "dataset_id", "datasetId")

    category = source_record.get("category")
    if isinstance(category, dict):
        category_id = category.get("id")
        category_name = category.get("name")
    else:
        category_id = None
        category_name = category

    subcategory = source_record.get("subcategory")
    if isinstance(subcategory, dict):
        subcategory_id = subcategory.get("id")
        subcategory_name = subcategory.get("name")
    else:
        subcategory_id = None
        subcategory_name = subcategory

    if not field_id:
        raise ValueError("Field record is missing an ID.")

    if not dataset_id:
        raise ValueError(
            f"Field {field_id!r} is missing its dataset ID."
        )

    observed_compatibility = compatibility

    if observed_compatibility is None and all(
        key in source_record
        for key in ("region", "universe", "delay")
    ):
        observed_compatibility = {
            "region": source_record["region"],
            "universe": source_record["universe"],
            "delay": source_record["delay"],
            "evidence": "observed_field_response",
        }

    normalized = {
        "id": str(field_id),
        "name": _first(source_record, "name"),
        "dataset_id": str(dataset_id),
        "dataset_name": dataset_name,
        "category": category_name,
        "category_id": category_id,
        "subcategory": subcategory_name,
        "subcategory_id": subcategory_id,
        "type": _first(source_record, "type", "data_type", "dataType"),
        "description": _first(source_record, "description"),
        "date_coverage": _first(source_record, "dateCoverage"),
        "coverage": _first(source_record, "coverage"),
        "user_count": _first(source_record, "userCount"),
        "alpha_count": _first(source_record, "alphaCount"),
        "pyramid_multiplier": _first(source_record, "pyramidMultiplier"),
        "themes": deepcopy(source_record.get("themes", [])),
        "date_created": _first(source_record, "dateCreated"),
        "underutilized": _first(source_record, "underutilized"),
        "compatibility": [],
        "evidence": evidence,
        "source_record": deepcopy(source_record),
    }

    if observed_compatibility:
        normalized["compatibility"].append(
            deepcopy(observed_compatibility)
        )

    return normalized



def build_catalogue(
    records: list[dict],
    compatibility: dict | None = None,
    evidence: str = "synthetic",
) -> dict:
    """Build a field catalogue from source records."""
    fields = [
        normalize_field(
            record,
            compatibility=compatibility,
            evidence=evidence,
        )
        for record in records
    ]

    ids = [field["id"] for field in fields]

    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate field IDs found in input records.")

    return {
        "catalogue_version": CATALOGUE_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "field_count": len(fields),
        "fields": fields,
    }


def merge_catalogues(existing: dict, incoming: dict) -> dict:
    """
    Merge field observations while preserving source records.

    A field can have multiple compatibility observations.
    Missing metadata is filled, while conflicting metadata is recorded.
    """
    merged = deepcopy(existing)
    merged_fields = {
        field["id"]: field
        for field in merged.get("fields", [])
    }

    for new_field in incoming.get("fields", []):
        field_id = new_field["id"]

        if field_id not in merged_fields:
            item = deepcopy(new_field)
            records = item.setdefault("source_records", [])
            source = item.get("source_record")

            if source and source not in records:
                records.append(deepcopy(source))

            merged_fields[field_id] = item
            continue

        current = merged_fields[field_id]

        source_records = current.setdefault("source_records", [])
        existing_source = current.get("source_record")

        if existing_source and existing_source not in source_records:
            source_records.append(deepcopy(existing_source))

        conflicts = current.setdefault("metadata_conflicts", [])

        for key in (
            "name",
            "dataset_id",
            "category",
            "type",
            "description",
        ):
            old_value = current.get(key)
            new_value = new_field.get(key)

            if old_value is None and new_value is not None:
                current[key] = new_value
            elif (
                old_value is not None
                and new_value is not None
                and old_value != new_value
            ):
                conflict = {
                    "attribute": key,
                    "existing": old_value,
                    "incoming": new_value,
                }
                if conflict not in conflicts:
                    conflicts.append(conflict)

        observations = current.setdefault("compatibility", [])

        for observation in new_field.get("compatibility", []):
            if observation not in observations:
                observations.append(deepcopy(observation))

        source_records = current.setdefault("source_records", [])
        incoming_source = new_field.get("source_record")

        if incoming_source and incoming_source not in source_records:
            source_records.append(deepcopy(incoming_source))

    merged["fields"] = list(merged_fields.values())
    merged["field_count"] = len(merged["fields"])
    merged["generated_at"] = datetime.now(timezone.utc).isoformat()

    return merged


def search_fields(
    catalogue: dict,
    query: str | None = None,
    dataset_id: str | None = None,
    category: str | None = None,
    region: str | None = None,
    universe: str | None = None,
    delay: int | None = None,
) -> list[dict]:
    """Search fields using metadata and observed compatibility."""
    results = []

    for field in catalogue.get("fields", []):
        if dataset_id and field.get("dataset_id") != dataset_id:
            continue

        if category and (
            field.get("category") or ""
        ).lower() != category.lower():
            continue

        if query:
            searchable = " ".join(
                str(field.get(key) or "")
                for key in ("id", "name", "description", "dataset_id")
            ).lower()

            if query.lower() not in searchable:
                continue

        if region or universe or delay is not None:
            matched = False

            for observation in field.get("compatibility", []):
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

        results.append(field)

    return results


def validate_catalogue(catalogue: dict) -> list[str]:
    """Return validation errors. An empty list means valid."""
    errors = []

    fields = catalogue.get("fields")

    if not isinstance(fields, list):
        return ["Catalogue fields must be a list."]

    seen_ids = set()

    for index, field in enumerate(fields):
        if not isinstance(field, dict):
            errors.append(f"Field at index {index} must be an object.")
            continue

        field_id = field.get("id")
        dataset_id = field.get("dataset_id")

        if not field_id:
            errors.append(f"Field at index {index} has no ID.")
        elif field_id in seen_ids:
            errors.append(f"Duplicate field ID: {field_id}")
        else:
            seen_ids.add(field_id)

        if not dataset_id:
            errors.append(
                f"Field {field_id or index} has no dataset ID."
            )

        if not isinstance(field.get("compatibility", []), list):
            errors.append(
                f"Field {field_id or index} compatibility must be a list."
            )

    declared_count = catalogue.get("field_count")
    if declared_count is not None and declared_count != len(fields):
        errors.append("field_count does not match the fields list.")

    return errors


def save_catalogue(catalogue: dict, path: str | Path) -> Path:
    """Save a field catalogue as JSON atomically."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    temporary = destination.with_suffix(".json.tmp")

    with temporary.open("w", encoding="utf-8") as file:
        json.dump(catalogue, file, indent=2, ensure_ascii=False)
        file.write("\n")

    temporary.replace(destination)

    return destination


def load_catalogue(path: str | Path) -> dict:
    """Load a field catalogue from JSON."""
    with Path(path).open("r", encoding="utf-8") as file:
        return json.load(file)
