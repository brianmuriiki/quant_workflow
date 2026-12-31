
"""Local BRAIN data-category intelligence."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]

SOURCE = ROOT / "knowledge/metadata/data_categories.json"
OUTPUT = ROOT / "knowledge/fields/category_catalogue.json"


class CategoryCatalogueError(Exception):
    pass


def load_categories():
    if not SOURCE.exists():
        raise CategoryCatalogueError(
            f"Category metadata not found: {SOURCE}"
        )

    try:
        data = json.loads(SOURCE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CategoryCatalogueError(
            "Unable to read category metadata."
        ) from exc

    if not isinstance(data, list):
        raise CategoryCatalogueError(
            "Expected a list of categories."
        )

    return data


def build_catalogue():
    categories = load_categories()
    records = []

    for parent in categories:
        parent_id = parent.get("id")
        parent_regions = parent.get("region", [])

        records.append({
            "id": parent_id,
            "name": parent.get("name"),
            "parent_id": None,
            "level": "category",
            "dataset_count": parent.get("datasetCount"),
            "field_count": parent.get("fieldCount"),
            "value_score": parent.get("valueScore"),
            "regions": parent_regions,
            "region_source": "category_metadata",
        })

        for child in parent.get("children", []):
            records.append({
                "id": child.get("id"),
                "name": child.get("name"),
                "parent_id": parent_id,
                "level": "subcategory",
                "dataset_count": child.get("datasetCount"),
                "field_count": child.get("fieldCount"),
                "value_score": child.get("valueScore"),
                "regions": parent_regions,
                "region_source": "inherited_from_parent",
            })

    return {
        "schema_version": 1,
        "source": "cached_data_categories",
        "complete_field_catalogue": False,
        "category_count": len(categories),
        "subcategory_count": len(records) - len(categories),
        "record_count": len(records),
        "records": records,
        "notes": [
            "Counts are platform metadata statistics.",
            "Subcategory regions are inherited from their parent.",
            "Inherited regions are not independent subcategory verification.",
            "Category value scores are not expected alpha performance.",
            "Individual field compatibility must be verified separately.",
        ],
    }


def save_catalogue(catalogue):
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    temporary = OUTPUT.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(catalogue, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temporary.replace(OUTPUT)

    return OUTPUT


def search_categories(
    catalogue,
    keyword=None,
    region=None,
    level=None,
):
    results = []

    for record in catalogue["records"]:
        if keyword:
            searchable = (
                record["id"] + " " + record["name"]
            ).lower()

            if keyword.lower() not in searchable:
                continue

        if region and region.upper() not in record["regions"]:
            continue

        if level and record["level"] != level:
            continue

        results.append(record)

    return results


def build_and_save():
    catalogue = build_catalogue()
    path = save_catalogue(catalogue)

    print("CATEGORY CATALOGUE CREATED")
    print("Categories:", catalogue["category_count"])
    print("Subcategories:", catalogue["subcategory_count"])
    print("Total records:", catalogue["record_count"])
    print("Output:", path)

    return catalogue
