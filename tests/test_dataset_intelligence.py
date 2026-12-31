
import pytest

from brain_research.dataset_intelligence.datasets import (
    extract_records,
    normalize_dataset,
    build_catalogue,
    search_datasets,
    validate_catalogue,
    merge_catalogues,
    DatasetCatalogueError,
)


def sample_payload():
    return {
        "count": 2,
        "results": [
            {
                "id": "dataset_a",
                "name": "Fundamental Data",
                "description": "Example fundamental dataset",
                "category": "fundamental",
                "fieldCount": 100,
            },
            {
                "id": "dataset_b",
                "name": "Analyst Estimates",
                "description": "Example analyst dataset",
                "category": "analyst",
                "fieldCount": 200,
            },
        ],
    }


# Basic dataset tests

def test_extract_records():
    assert len(extract_records(sample_payload())) == 2


def test_normalize_dataset():
    result = normalize_dataset({
        "id": "dataset_a",
        "name": "Fundamental Data",
    })

    assert result["id"] == "dataset_a"
    assert result["name"] == "Fundamental Data"


def test_missing_dataset_id():
    with pytest.raises(DatasetCatalogueError):
        normalize_dataset({"name": "Missing ID"})


def test_build_catalogue():
    catalogue = build_catalogue(
        sample_payload(), "CHN", "TOP2000U", 1
    )

    assert catalogue["record_count"] == 2
    assert catalogue["datasets"][0]["compatibility"][0]["region"] == "CHN"


def test_duplicate_ids_are_deduplicated():
    payload = [
        {"id": "same", "name": "First"},
        {"id": "same", "name": "Second"},
    ]

    catalogue = build_catalogue(payload, "CHN", "TOP2000U", 1)

    assert catalogue["record_count"] == 1


def test_search_by_category():
    catalogue = build_catalogue(
        sample_payload(), "CHN", "TOP2000U", 1
    )

    results = search_datasets(catalogue, category="analyst")

    assert len(results) == 1
    assert results[0]["id"] == "dataset_b"


def test_invalid_catalogue():
    errors = validate_catalogue({
        "datasets": [{"name": "Missing ID"}]
    })

    assert errors


# Multi-configuration integration tests

def test_merge_same_dataset_across_regions():
    chn = build_catalogue(
        [{"id": "shared", "name": "Shared Dataset"}],
        "CHN", "TOP2000U", 1,
    )

    asi = build_catalogue(
        [{"id": "shared", "name": "Shared Dataset"}],
        "ASI", "TOP500", 1,
    )

    merged = merge_catalogues(chn, asi)

    assert merged["record_count"] == 1
    assert len(merged["datasets"][0]["compatibility"]) == 2


def test_merge_does_not_duplicate_observations():
    first = build_catalogue(
        [{"id": "shared", "name": "Shared Dataset"}],
        "CHN", "TOP2000U", 1,
    )

    second = build_catalogue(
        [{"id": "shared", "name": "Shared Dataset"}],
        "CHN", "TOP2000U", 1,
    )

    merged = merge_catalogues(first, second)

    assert len(merged["datasets"]) == 1
    assert len(merged["datasets"][0]["compatibility"]) == 1


def test_search_requires_matching_region_and_universe():
    chn = build_catalogue(
        [{"id": "shared", "name": "Shared Dataset"}],
        "CHN", "TOP2000U", 1,
    )

    asi = build_catalogue(
        [{"id": "shared", "name": "Shared Dataset"}],
        "ASI", "TOP500", 1,
    )

    merged = merge_catalogues(chn, asi)

    assert len(search_datasets(
        merged, region="CHN", universe="TOP2000U"
    )) == 1

    assert len(search_datasets(
        merged, region="CHN", universe="TOP500"
    )) == 0


def test_metadata_conflicts_are_preserved():
    first = build_catalogue(
        [{"id": "shared", "name": "Original Name"}],
        "CHN", "TOP2000U", 1,
    )

    second = build_catalogue(
        [{"id": "shared", "name": "Different Name"}],
        "ASI", "TOP500", 1,
    )

    merged = merge_catalogues(first, second)
    dataset = merged["datasets"][0]

    assert dataset["name"] == "Original Name"
    assert len(dataset["metadata_conflicts"]) == 1
def test_normalize_verified_brain_dataset_schema():
    record = {
        "id": "acquisition_model",
        "name": "Corporate Acquisition Likelihood Model",
        "description": "Predictive acquisition dataset",
        "category": {
            "id": "other",
            "name": "Other",
        },
        "subcategory": {
            "id": "other-aiml-data",
            "name": "AI/ML Data",
        },
        "region": "CHN",
        "delay": 1,
        "universe": "TOP2000U",
        "dateCoverage": 0.9507,
        "coverage": 0.9961,
        "valueScore": 4.0,
        "userCount": 138,
        "alphaCount": 216,
        "fieldCount": 15,
        "pyramidMultiplier": 1.8,
        "themes": [],
        "dateUpdated": "2026-03-01",
        "underutilized": True,
        "researchPapers": [],
    }

    result = normalize_dataset(record)

    assert result["id"] == "acquisition_model"
    assert result["category"] == "Other"
    assert result["category_id"] == "other"
    assert result["subcategory"] == "AI/ML Data"
    assert result["subcategory_id"] == "other-aiml-data"
    assert result["region"] == "CHN"
    assert result["universe"] == "TOP2000U"
    assert result["field_count"] == 15
    assert result["coverage"] == 0.9961
    assert result["value_score"] == 4.0
    assert result["underutilized"] is True
    assert result["source_record"] == record


def test_normalize_preserves_unknown_source_attributes():
    record = {
        "id": "dataset_extra",
        "custom_attribute": "preserve_me",
    }

    result = normalize_dataset(record)

    assert result["source_record"]["custom_attribute"] == "preserve_me"


def test_build_catalogue_uses_observed_configuration():
    record = {
        "id": "acquisition_model",
        "region": "CHN",
        "delay": 1,
        "universe": "TOP2000U",
    }

    catalogue = build_catalogue(
        {"count": 1, "results": [record]},
        "CHN",
        "TOP2000U",
        1,
    )

    dataset = catalogue["datasets"][0]

    assert dataset["compatibility"][0] == {
        "region": "CHN",
        "universe": "TOP2000U",
        "delay": 1,
        "evidence": "observed_response",
    }