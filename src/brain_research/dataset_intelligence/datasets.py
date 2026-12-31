
"""Local dataset catalogue with multi-configuration compatibility."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]

CATALOGUE_PATH = (
    ROOT / "knowledge" / "fields" / "dataset_catalogue.json"
)


class DatasetCatalogueError(Exception):
    pass


def extract_records(payload):
    if isinstance(payload, list):
        return payload

    if not isinstance(payload, dict):
        raise DatasetCatalogueError(
            "Dataset response must be a list or dictionary."
        )

    for key in ("results", "data", "datasets"):
        value = payload.get(key)
        if isinstance(value, list):
            return value

    raise DatasetCatalogueError(
        "Could not identify dataset records in response."
    )


def normalize_dataset(record):
    """Normalize a verified BRAIN dataset record while preserving its source."""

    if not isinstance(record, dict):
        raise DatasetCatalogueError(
            "Every dataset record must be a dictionary."
        )

    dataset_id = record.get("id")

    if not dataset_id:
        raise DatasetCatalogueError(
            "Dataset record is missing its ID."
        )

    category = record.get("category")
    subcategory = record.get("subcategory")

    def extract_name(value):
        if isinstance(value, dict):
            return value.get("name") or value.get("id")
        return value

    return {
        "id": str(dataset_id),
        "name": record.get("name"),
        "description": record.get("description"),

        "category": extract_name(category),
        "category_id": (
            category.get("id") if isinstance(category, dict) else None
        ),

        "subcategory": extract_name(subcategory),
        "subcategory_id": (
            subcategory.get("id")
            if isinstance(subcategory, dict)
            else None
        ),

        "region": record.get("region"),
        "delay": record.get("delay"),
        "universe": record.get("universe"),

        "date_coverage": record.get("dateCoverage"),
        "coverage": record.get("coverage"),
        "value_score": record.get("valueScore"),

        "user_count": record.get("userCount"),
        "alpha_count": record.get("alphaCount"),
        "field_count": record.get("fieldCount"),

        "pyramid_multiplier": record.get("pyramidMultiplier"),
        "themes": record.get("themes", []),
        "date_updated": record.get("dateUpdated"),
        "underutilized": record.get("underutilized"),
        "research_papers": record.get("researchPapers", []),

        "dataset_type": record.get("type"),

        # Preserve every original API attribute.
        "source_record": record,

        "compatibility": [],
        "metadata_conflicts": [],
    }

def build_catalogue(payload, region, universe, delay):
    """Create a catalogue from one observed API response."""

    records = extract_records(payload)
    datasets = {}
    configuration = {
        "region": region,
        "universe": universe,
        "delay": delay,
    }

    for record in records:
        normalized = normalize_dataset(record)
        dataset_id = normalized["id"]

        compatibility = {
            **configuration,
            "evidence": "observed_response",
        }

        if dataset_id not in datasets:
            normalized["compatibility"].append(compatibility)
            datasets[dataset_id] = normalized
        else:
            existing = datasets[dataset_id]

            if compatibility not in existing["compatibility"]:
                existing["compatibility"].append(compatibility)

    return {
        "schema_version": 2,
        "record_count": len(datasets),
        "complete_field_catalogue": False,
        "datasets": list(datasets.values()),
    }


def merge_catalogues(existing, incoming):
    """Merge observations without duplicating dataset IDs."""

    if not isinstance(existing, dict):
        raise DatasetCatalogueError(
            "Existing catalogue must be a dictionary."
        )

    if not isinstance(incoming, dict):
        raise DatasetCatalogueError(
            "Incoming catalogue must be a dictionary."
        )

    merged = {}
    ordered_ids = []

    def add_catalogue(catalogue):
        for dataset in catalogue.get("datasets", []):
            dataset_id = dataset.get("id")

            if not dataset_id:
                raise DatasetCatalogueError(
                    "Cannot merge a dataset without an ID."
                )

            dataset_id = str(dataset_id)

            if dataset_id not in merged:
                item = dict(dataset)
                item["id"] = dataset_id
                item["compatibility"] = list(
                    item.get("compatibility", [])
                )
                item["metadata_conflicts"] = list(
                    item.get("metadata_conflicts", [])
                )

                merged[dataset_id] = item
                ordered_ids.append(dataset_id)
                continue

            current = merged[dataset_id]

            # Preserve existing metadata, filling missing values.
            for key in (
                "name",
                "description",
                "category",
                "field_count",
                "dataset_type",
            ):
                old_value = current.get(key)
                new_value = dataset.get(key)

                if old_value is None and new_value is not None:
                    current[key] = new_value

                elif (
                    old_value is not None
                    and new_value is not None
                    and old_value != new_value
                ):
                    conflict = {
                        "field": key,
                        "existing": old_value,
                        "incoming": new_value,
                    }

                    if conflict not in current["metadata_conflicts"]:
                        current["metadata_conflicts"].append(conflict)

            # Preserve distinct source records.
            old_source = current.get("source_record")
            new_source = dataset.get("source_record")

            if old_source is None and new_source is not None:
                current["source_record"] = new_source
            elif (
                old_source is not None
                and new_source is not None
                and old_source != new_source
            ):
                current.setdefault("additional_source_records", [])

                if new_source not in current["additional_source_records"]:
                    current["additional_source_records"].append(new_source)

            for observation in dataset.get("compatibility", []):
                if observation not in current["compatibility"]:
                    current["compatibility"].append(observation)

    add_catalogue(existing)
    add_catalogue(incoming)

    result = {
        "schema_version": 2,
        "record_count": len(merged),
        "complete_field_catalogue": False,
        "datasets": [merged[key] for key in ordered_ids],
    }

    return result


def save_catalogue(catalogue, path=CATALOGUE_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary = path.with_suffix(".json.tmp")

    with temporary.open("w", encoding="utf-8") as file:
        json.dump(catalogue, file, indent=2, ensure_ascii=False)

    temporary.replace(path)

    return path


def load_catalogue(path=CATALOGUE_PATH):
    path = Path(path)

    if not path.exists():
        return None

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def search_datasets(
    catalogue,
    keyword=None,
    category=None,
    region=None,
    universe=None,
):
    results = []

    for dataset in catalogue.get("datasets", []):
        observations = dataset.get("compatibility", [])

        # Support older catalogue records during migration.
        if isinstance(observations, dict):
            observations = [observations]

        if region and not any(
            item.get("region") == region for item in observations
        ):
            continue

        if universe and not any(
            item.get("universe") == universe for item in observations
        ):
            continue

        if region and universe:
            if not any(
                item.get("region") == region
                and item.get("universe") == universe
                for item in observations
            ):
                continue

        if category:
            value = dataset.get("category") or ""
            if value.lower() != category.lower():
                continue

        if keyword:
            searchable = " ".join(
                str(dataset.get(key) or "")
                for key in ("id", "name", "description", "category")
            ).lower()

            if keyword.lower() not in searchable:
                continue

        results.append(dataset)

    return results


def validate_catalogue(catalogue):
    errors = []

    if not isinstance(catalogue, dict):
        return ["Catalogue must be a dictionary."]

    datasets = catalogue.get("datasets")

    if not isinstance(datasets, list):
        return ["Catalogue datasets must be a list."]

    seen = set()

    for index, dataset in enumerate(datasets):
        if not isinstance(dataset, dict):
            errors.append(f"Record {index} is not a dictionary.")
            continue

        dataset_id = dataset.get("id")

        if not dataset_id:
            errors.append(f"Record {index} has no ID.")
            continue

        if dataset_id in seen:
            errors.append(f"Duplicate dataset ID: {dataset_id}")

        seen.add(dataset_id)

        observations = dataset.get("compatibility")

        if not isinstance(observations, (list, dict)):
            errors.append(
                f"Dataset {dataset_id} has invalid compatibility data."
            )
            continue

        if isinstance(observations, dict):
            observations = [observations]

        for observation in observations:
            if not isinstance(observation, dict):
                errors.append(
                    f"Dataset {dataset_id} has an invalid observation."
                )
                continue

            for field in ("region", "universe", "delay"):
                if observation.get(field) is None:
                    errors.append(
                        f"Dataset {dataset_id}: missing {field}."
                    )

    return errors
