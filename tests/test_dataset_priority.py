from brain_research.dataset_intelligence.priority import (
    PRIORITY_CATEGORIES,
    build_priority_report,
    classify_dataset_priority,
    save_priority_report,
)


def dataset(dataset_id, **overrides):
    record = {
        "id": dataset_id,
        "name": "Analyst Estimates Consensus",
        "description": "Analyst estimate revision data.",
        "category": "Analyst",
        "subcategory": "Analyst Estimates",
        "field_count": 40,
        "coverage": 0.9,
        "date_coverage": 0.8,
        "date_updated": "2026-01-01",
        "dataset_type": "MATRIX",
        "category_id": "analyst",
        "value_score": 4.5,
        "user_count": 10,
        "alpha_count": 50,
        "underutilized": False,
        "compatibility": [
            {
                "region": "CHN",
                "universe": "TOP2000U",
                "delay": 1,
                "evidence": "observed_response",
            }
        ],
    }
    record.update(overrides)
    return record


def field(field_id, dataset_id):
    return {
        "id": field_id,
        "dataset_id": dataset_id,
        "description": "x",
    }


def test_priority_categories_order():
    assert PRIORITY_CATEGORIES[0] == "Analyst estimates"
    assert PRIORITY_CATEGORIES[-1] == "Macro"


def test_classify_analyst_macro():
    assert classify_dataset_priority(
        dataset("a")
    )["category_bucket"] == "Analyst estimates"

    macro = dataset(
        "macro1",
        name="Macro Indicators",
        description="Inflation and interest rate data.",
        category="Macro",
        subcategory="Macro",
    )
    assert classify_dataset_priority(
        macro
    )["category_bucket"] == "Macro"


def test_priority_report_scores_and_ranking():
    datasets = {
        "datasets": [
            dataset("analyst_ds"),
            dataset(
                "macro_ds",
                name="Macro Indicators",
                description="Country macroeconomic series.",
                category="Macro",
                subcategory="Macro",
                field_count=10,
            ),
        ]
    }
    fields = {
        "fields": [
            field("f1", "analyst_ds"),
            field("f2", "analyst_ds"),
        ]
    }

    report = build_priority_report(
        datasets, fields, "CHN", "TOP2000U", 1
    )

    assert report["dataset_count"] == 2
    assert report["score_semantics"] == (
        "research_priority_score_not_alpha_performance"
    )
    first = report["datasets"][0]
    assert first["dataset_id"] == "analyst_ds"
    assert first["priority_rank"] == 1
    assert first["catalogued_field_count"] == 2
    assert first["ingestion_status"] == "partial"
    assert first["score_components"]["configuration_compatibility"] == 1.0
    assert "explanations" not in first
    assert first["component_explanations"]
    assert first["platform_value_score_metadata_only"] == 4.5
    assert first["update_frequency_available"] is False
    # Macro must be scored lower on relevance than analyst estimates.
    macro = next(
        item for item in report["datasets"]
        if item["dataset_id"] == "macro_ds"
    )
    assert (
        macro["score_components"]["research_relevance"]
        < first["score_components"]["research_relevance"]
    )


def test_compatibility_requires_exact_observation():
    datasets = {
        "datasets": [
            dataset(
                "ds",
                compatibility=[
                    {
                        "region": "ASI",
                        "universe": "TOP500",
                        "delay": 1,
                        "evidence": "observed_response",
                    }
                ],
            )
        ]
    }
    report = build_priority_report(
        datasets, {"fields": []}, "CHN", "TOP2000U", 1
    )
    entry = report["datasets"][0]
    assert entry["score_components"]["configuration_compatibility"] == 0.0
    assert entry["catalogued_field_count"] == 0
    assert entry["ingestion_status"] == "not_ingested"


def test_save_priority_report(tmp_path):
    report = {"dataset_count": 0, "datasets": []}
    path = save_priority_report(report, tmp_path / "priority.json")
    assert path.exists()
    assert not (tmp_path / "priority.json.tmp").exists()


def test_category_metadata_takes_precedence_over_description():
    model_dataset = dataset(
        "model_ds",
        name="ML Model",
        description="Predictive model using analyst estimate inputs.",
        category="Model",
        subcategory="AI/ML Data",
    )
    assert classify_dataset_priority(
        model_dataset
    )["category_bucket"] == "Model and predictive data"
