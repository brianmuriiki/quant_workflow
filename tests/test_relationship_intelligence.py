
from brain_research.dataset_intelligence.datasets import (
    build_catalogue as build_dataset_catalogue,
)

from brain_research.field_intelligence.fields import (
    build_catalogue as build_field_catalogue,
)

from brain_research.relationship_intelligence.relationships import (
    build_relationship_catalogue,
    search_relationships,
    validate_relationship_catalogue,
    save_relationship_catalogue,
    load_relationship_catalogue,
)


DATASETS = [
    {
        "id": "dataset_analyst_001",
        "name": "Analyst Estimates",
        "category": "analyst",
        "fieldCount": 1,
    },
    {
        "id": "dataset_fundamental_001",
        "name": "Fundamental Data",
        "category": "fundamental",
        "fieldCount": 1,
    },
]

FIELDS = [
    {
        "id": "field_eps_001",
        "name": "Expected EPS",
        "dataset_id": "dataset_analyst_001",
        "category": "analyst",
        "type": "MATRIX",
        "description": "Analyst expected earnings per share.",
    },
    {
        "id": "field_sales_002",
        "name": "Sales Growth",
        "dataset_id": "dataset_fundamental_001",
        "category": "fundamental",
        "type": "MATRIX",
        "description": "Company sales growth measure.",
    },
    {
        "id": "field_orphan_003",
        "name": "Unknown Field",
        "dataset_id": "dataset_missing_999",
        "category": "other",
        "type": "MATRIX",
        "description": "Field whose dataset is unavailable.",
    },
]

CHN_OBSERVATION = {
    "region": "CHN",
    "universe": "TOP2000U",
    "delay": 1,
}


def make_catalogue():
    datasets = build_dataset_catalogue(
        DATASETS,
        region="CHN",
        universe="TOP2000U",
        delay=1,
    )

    fields = build_field_catalogue(
        FIELDS,
        compatibility=CHN_OBSERVATION,
        evidence="synthetic",
    )

    return build_relationship_catalogue(datasets, fields)


def test_build_relationship_catalogue():
    catalogue = make_catalogue()

    assert catalogue["dataset_count"] == 2
    assert catalogue["relationship_count"] == 2
    assert catalogue["orphan_field_count"] == 1


def test_relationship_connects_correct_dataset():
    catalogue = make_catalogue()

    result = search_relationships(
        catalogue,
        dataset_id="dataset_analyst_001",
    )

    assert len(result) == 1
    assert result[0]["field_id"] == "field_eps_001"
    assert result[0]["dataset_name"] == "Analyst Estimates"


def test_orphan_fields_are_reported():
    catalogue = make_catalogue()

    assert catalogue["orphan_fields"][0]["field_id"] == (
        "field_orphan_003"
    )


def test_search_by_field_name():
    catalogue = make_catalogue()

    result = search_relationships(
        catalogue,
        query="Expected EPS",
    )

    assert len(result) == 1


def test_search_by_category():
    catalogue = make_catalogue()

    result = search_relationships(
        catalogue,
        category="analyst",
    )

    assert len(result) == 1


def test_search_by_field_compatibility():
    catalogue = make_catalogue()

    result = search_relationships(
        catalogue,
        region="CHN",
        universe="TOP2000U",
        delay=1,
    )

    assert len(result) == 2


def test_dataset_compatibility_is_not_field_compatibility():
    datasets = build_dataset_catalogue(
        DATASETS,
        region="CHN",
        universe="TOP2000U",
        delay=1,
    )

    fields = build_field_catalogue(FIELDS)

    catalogue = build_relationship_catalogue(datasets, fields)

    result = search_relationships(
        catalogue,
        region="CHN",
        universe="TOP2000U",
        delay=1,
    )

    assert result == []


def test_validate_relationship_catalogue():
    catalogue = make_catalogue()

    assert validate_relationship_catalogue(catalogue) == []


def test_save_and_load_relationship_catalogue(tmp_path):
    catalogue = make_catalogue()
    path = tmp_path / "relationships.json"

    save_relationship_catalogue(catalogue, path)
    loaded = load_relationship_catalogue(path)

    assert loaded["relationship_count"] == 2
    assert loaded["orphan_field_count"] == 1
