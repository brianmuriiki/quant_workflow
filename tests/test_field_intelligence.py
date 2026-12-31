
import pytest

from brain_research.field_intelligence.fields import (
    build_catalogue,
    merge_catalogues,
    normalize_field,
    search_fields,
    validate_catalogue,
    save_catalogue,
    load_catalogue,
)


SAMPLE_FIELDS = [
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
]


CHN_OBSERVATION = {
    "region": "CHN",
    "universe": "TOP2000U",
    "delay": 1,
}


ASI_OBSERVATION = {
    "region": "ASI",
    "universe": "TOP500",
    "delay": 1,
}


def test_normalize_field():
    field = normalize_field(SAMPLE_FIELDS[0])

    assert field["id"] == "field_eps_001"
    assert field["dataset_id"] == "dataset_analyst_001"
    assert field["category"] == "analyst"
    assert field["compatibility"] == []


def test_normalize_field_rejects_missing_id():
    with pytest.raises(ValueError):
        normalize_field({
            "dataset_id": "dataset_001",
            "name": "Missing ID",
        })


def test_normalize_field_rejects_missing_dataset():
    with pytest.raises(ValueError):
        normalize_field({
            "id": "field_001",
            "name": "Missing dataset",
        })


def test_build_catalogue():
    catalogue = build_catalogue(
        SAMPLE_FIELDS,
        compatibility=CHN_OBSERVATION,
        evidence="synthetic",
    )

    assert catalogue["field_count"] == 2
    assert len(catalogue["fields"]) == 2
    assert catalogue["fields"][0]["compatibility"] == [
        CHN_OBSERVATION
    ]


def test_build_catalogue_rejects_duplicate_ids():
    duplicate_records = [
        SAMPLE_FIELDS[0],
        SAMPLE_FIELDS[0],
    ]

    with pytest.raises(ValueError):
        build_catalogue(duplicate_records)


def test_search_by_dataset():
    catalogue = build_catalogue(SAMPLE_FIELDS)

    results = search_fields(
        catalogue,
        dataset_id="dataset_analyst_001",
    )

    assert len(results) == 1
    assert results[0]["id"] == "field_eps_001"


def test_search_by_category():
    catalogue = build_catalogue(SAMPLE_FIELDS)

    results = search_fields(
        catalogue,
        category="fundamental",
    )

    assert len(results) == 1
    assert results[0]["id"] == "field_sales_002"


def test_search_by_text():
    catalogue = build_catalogue(SAMPLE_FIELDS)

    results = search_fields(
        catalogue,
        query="earnings per share",
    )

    assert len(results) == 1
    assert results[0]["id"] == "field_eps_001"


def test_search_by_observed_region():
    catalogue = build_catalogue(
        SAMPLE_FIELDS,
        compatibility=CHN_OBSERVATION,
    )

    results = search_fields(
        catalogue,
        region="CHN",
        universe="TOP2000U",
        delay=1,
    )

    assert len(results) == 2


def test_dataset_compatibility_is_not_inherited():
    catalogue = build_catalogue(SAMPLE_FIELDS)

    results = search_fields(
        catalogue,
        region="CHN",
        universe="TOP2000U",
        delay=1,
    )

    assert results == []


def test_merge_multiple_observations():
    first = build_catalogue(
        [SAMPLE_FIELDS[0]],
        compatibility=CHN_OBSERVATION,
    )

    second = build_catalogue(
        [SAMPLE_FIELDS[0]],
        compatibility=ASI_OBSERVATION,
    )

    merged = merge_catalogues(first, second)

    assert merged["field_count"] == 1
    assert len(merged["fields"][0]["compatibility"]) == 2


def test_validate_catalogue():
    catalogue = build_catalogue(SAMPLE_FIELDS)

    assert validate_catalogue(catalogue) == []


def test_validate_detects_missing_dataset():
    catalogue = {
        "field_count": 1,
        "fields": [
            {
                "id": "field_001",
                "compatibility": [],
            }
        ],
    }

    errors = validate_catalogue(catalogue)

    assert any("no dataset ID" in error for error in errors)


def test_save_and_load_catalogue(tmp_path):
    catalogue = build_catalogue(SAMPLE_FIELDS)
    destination = tmp_path / "fields.json"

    save_catalogue(catalogue, destination)
    loaded = load_catalogue(destination)

    assert loaded["field_count"] == 2
    assert loaded["fields"][0]["id"] == "field_eps_001"

def test_normalize_verified_brain_field_schema():
    from brain_research.field_intelligence.fields import normalize_field

    source = {
        "id": "actual_update_flag_bps",
        "description": "Book value per share update flag.",
        "dataset": {
            "id": "analyst10",
            "name": "Performance-Weighted Analyst Estimates",
        },
        "category": {
            "id": "analyst",
            "name": "Analyst",
        },
        "subcategory": {
            "id": "analyst-analyst-estimates",
            "name": "Analyst Estimates",
        },
        "region": "CHN",
        "delay": 1,
        "universe": "TOP2000U",
        "type": "MATRIX",
        "dateCoverage": 1.0,
        "coverage": 1.0,
        "userCount": 13,
        "alphaCount": 20,
        "pyramidMultiplier": 1.8,
        "themes": [],
        "dateCreated": "2026-04-01",
        "underutilized": True,
    }

    field = normalize_field(
        source,
        evidence="verified_api",
    )

    assert field["id"] == "actual_update_flag_bps"
    assert field["dataset_id"] == "analyst10"
    assert field["dataset_name"] == "Performance-Weighted Analyst Estimates"
    assert field["category_id"] == "analyst"
    assert field["category"] == "Analyst"
    assert field["subcategory_id"] == "analyst-analyst-estimates"
    assert field["type"] == "MATRIX"
    assert field["coverage"] == 1.0
    assert field["compatibility"] == [
        {
            "region": "CHN",
            "universe": "TOP2000U",
            "delay": 1,
            "evidence": "observed_field_response",
        }
    ]
    assert field["source_record"] == source
