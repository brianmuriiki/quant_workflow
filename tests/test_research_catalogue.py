
from brain_research.dataset_intelligence.datasets import (
    build_catalogue as build_dataset_catalogue,
)

from brain_research.field_intelligence.fields import (
    build_catalogue as build_field_catalogue,
)

from brain_research.research_catalogue.catalogue import (
    build_catalogue,
    search_catalogue,
    inspect_quality,
    validate_catalogue,
    save_catalogue,
    load_catalogue,
)


DATASETS = [
    {
        "id": "dataset_analyst_001",
        "name": "Analyst Estimates",
        "description": "Analyst financial estimates.",
        "category": "analyst",
        "fieldCount": 1,
    },
    {
        "id": "dataset_fundamental_001",
        "name": "Fundamental Data",
        "description": "Company fundamental information.",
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
        "description": "Field with missing dataset.",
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

    return build_catalogue(datasets, fields)


def test_build_unified_catalogue():
    catalogue = make_catalogue()

    assert catalogue["schema_version"] == 1
    assert len(catalogue["datasets"]["datasets"]) == 2
    assert len(catalogue["fields"]["fields"]) == 3
    assert catalogue["relationships"]["relationship_count"] == 2


def test_unified_search_by_keyword():
    result = search_catalogue(
        make_catalogue(),
        query="Expected EPS",
    )

    assert len(result["fields"]) == 1
    assert result["fields"][0]["id"] == "field_eps_001"


def test_unified_search_by_category():
    result = search_catalogue(
        make_catalogue(),
        category="analyst",
    )

    assert len(result["datasets"]) == 1
    assert len(result["fields"]) == 1


def test_unified_search_by_configuration():
    result = search_catalogue(
        make_catalogue(),
        region="CHN",
        universe="TOP2000U",
        delay=1,
    )

    assert len(result["datasets"]) == 2
    assert len(result["fields"]) == 3
    assert len(result["relationships"]) == 2


def test_field_compatibility_is_independent():
    datasets = build_dataset_catalogue(
        DATASETS,
        region="CHN",
        universe="TOP2000U",
        delay=1,
    )

    fields = build_field_catalogue(FIELDS)

    catalogue = build_catalogue(datasets, fields)

    result = search_catalogue(
        catalogue,
        region="CHN",
        universe="TOP2000U",
        delay=1,
    )

    assert len(result["datasets"]) == 2
    assert result["fields"] == []
    assert result["relationships"] == []


def test_quality_inspection_reports_orphans():
    quality = inspect_quality(make_catalogue())

    assert quality["counts"]["orphan_fields"] == 1
    assert quality["orphan_fields"][0]["field_id"] == (
        "field_orphan_003"
    )


def test_validate_unified_catalogue():
    assert validate_catalogue(make_catalogue()) == []


def test_save_and_load_unified_catalogue(tmp_path):
    catalogue = make_catalogue()
    path = tmp_path / "unified_catalogue.json"

    save_catalogue(catalogue, path)
    loaded = load_catalogue(path)

    assert loaded["schema_version"] == 1
    assert loaded["relationships"]["relationship_count"] == 2


# ---------------------------------------------------------------------------
# Extended unified catalogue capabilities (filters, navigation, evidence)
# ---------------------------------------------------------------------------

from brain_research.research_catalogue.catalogue import (
    dataset_field_navigation,
    compatibility_evidence_report,
)


def test_unified_search_subcategory_type_and_coverage():
    catalogue = make_catalogue()

    result = search_catalogue(
        catalogue,
        subcategory="Analyst Estimates",
        field_type="MATRIX",
    )
    assert result["fields"] == []

    catalogue2 = make_catalogue()
    # Give a field a subcategory and coverage value.
    catalogue2["fields"]["fields"][0]["subcategory"] = "Analyst Estimates"
    catalogue2["fields"]["fields"][0]["coverage"] = 0.9
    catalogue2["fields"]["fields"][1]["coverage"] = 0.4

    result = search_catalogue(
        catalogue2,
        subcategory="Analyst Estimates",
        field_type="matrix",
        min_coverage=0.8,
    )
    assert [f["id"] for f in result["fields"]] == ["field_eps_001"]
    assert [r["field_id"] for r in result["relationships"]] == [
        "field_eps_001"
    ]

    result = search_catalogue(catalogue2, min_coverage=0.5)
    assert [f["id"] for f in result["fields"]] == ["field_eps_001"]


def test_dataset_field_navigation_and_evidence():
    catalogue = make_catalogue()
    navigation = dataset_field_navigation(
        catalogue, "dataset_analyst_001"
    )
    assert navigation["dataset"]["id"] == "dataset_analyst_001"
    assert [f["id"] for f in navigation["fields"]] == ["field_eps_001"]
    assert len(navigation["relationships"]) == 1
    assert navigation["dataset_compatibility_evidence"]
    assert navigation["field_compatibility_evidence"][0][
        "field_id"
    ] == "field_eps_001"

    report = compatibility_evidence_report(catalogue)
    key = "CHN_TOP2000U_D1"
    assert report["configuration_summary"][key]["datasets"] == 2
    assert report["configuration_summary"][key]["fields"] == 3
    # Synthetic field observations built via normalize_field do not carry
    # an evidence attribute unless supplied.
    assert len(report["unverified_observations"]) == 3


def test_quality_reports_missing_descriptions_and_unverified_compat():
    catalogue = make_catalogue()
    catalogue["fields"]["fields"][0]["description"] = None
    catalogue["fields"]["fields"][1]["compatibility"] = [
        {"region": "CHN", "universe": "TOP2000U", "delay": 1}
    ]
    catalogue["fields"]["fields"][2]["compatibility"] = [
        {"region": "CHN", "delay": 1}
    ]

    quality = inspect_quality(catalogue)

    assert "field_eps_001" in quality["missing_field_descriptions"]
    assert quality["counts"]["unverified_compatibility"] >= 1
    assert quality["counts"]["incomplete_configurations"] == 1


def test_build_accepts_optional_catalogues():
    datasets = build_dataset_catalogue(
        DATASETS, region="CHN", universe="TOP2000U", delay=1
    )
    fields = build_field_catalogue(FIELDS)
    catalogue = build_catalogue(
        datasets,
        fields,
        category_catalogue={"records": []},
        platform_compatibility={"regions": []},
        dataset_priority={"datasets": []},
    )
    assert catalogue["categories"] == {"records": []}
    assert catalogue["platform_compatibility"] == {"regions": []}
    assert catalogue["dataset_priority"] == {"datasets": []}
