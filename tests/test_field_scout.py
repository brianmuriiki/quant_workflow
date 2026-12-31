from brain_research.field_scout.scout import (
    SCORE_SEMANTICS,
    _query_tokens,
    save_scout_results,
    score_field,
    scout_fields,
)


def make_field(field_id, **overrides):
    record = {
        "id": field_id,
        "dataset_id": "analyst10",
        "dataset_name": "Performance-Weighted Analyst Estimates",
        "category": "Analyst",
        "subcategory": "Analyst Estimates",
        "type": "MATRIX",
        "description": "Analyst estimate revision signal for earnings.",
        "coverage": 0.9,
        "date_coverage": 0.95,
        "user_count": 5,
        "alpha_count": 2,
        "underutilized": True,
        "date_created": "2026-01-01",
        "themes": [],
        "compatibility": [
            {
                "region": "CHN",
                "universe": "TOP2000U",
                "delay": 1,
                "evidence": "observed_field_response",
            }
        ],
    }
    record.update(overrides)
    return record


def test_score_field_components_and_explanations():
    scored = score_field(make_field("f1"))

    assert 0.0 <= scored["total_score"] <= 1.0
    assert scored["score_semantics"] == SCORE_SEMANTICS
    assert scored["score_components"]["compatibility_evidence"] == 1.0
    assert scored["score_components"]["metadata_quality"] == 1.0
    assert "analyst_estimates" in scored["matched_themes"]
    assert "earnings" in scored["matched_themes"]
    for key in scored["score_components"]:
        assert scored["component_explanations"][key]


def test_compatibility_evidence_requires_exact_profile_and_evidence():
    exact_no_evidence = make_field("a", compatibility=[
        {"region": "CHN", "universe": "TOP2000U", "delay": 1}
    ])
    other_profile = make_field("b", compatibility=[
        {
            "region": "ASI",
            "universe": "TOP500",
            "delay": 1,
            "evidence": "observed_field_response",
        }
    ])
    none = make_field("c", compatibility=[])

    assert score_field(exact_no_evidence)["score_components"][
        "compatibility_evidence"
    ] == 0.5
    assert score_field(other_profile)["score_components"][
        "compatibility_evidence"
    ] == 0.2
    assert score_field(none)["score_components"][
        "compatibility_evidence"
    ] == 0.0


def test_coverage_and_underutilized_scoring():
    high = score_field(make_field("f1"))
    low = score_field(make_field(
        "f2",
        coverage=0.1,
        date_coverage=0.1,
        underutilized=False,
        user_count=400,
        alpha_count=800,
    ))
    assert high["score_components"]["coverage"] > low["score_components"]["coverage"]
    assert high["score_components"]["exploration_priority"] > low[
        "score_components"
    ]["exploration_priority"]


def test_query_tokens_ignore_stopwords():
    assert _query_tokens("Find analyst estimate fields") == [
        "analyst",
        "estimate",
    ]


def test_scout_filters_and_ranking():
    catalogue = {
        "fields": [
            make_field("analyst_field", alpha_count=1),
            make_field(
                "no_compat_field",
                compatibility=[],
                alpha_count=500,
            ),
            make_field(
                "other_category",
                dataset_name="Price Volume Data",
                category="Price Volume",
                subcategory="Price Volume",
                description="Price volume technical momentum.",
                alpha_count=1,
            ),
            make_field(
                "low_coverage",
                coverage=0.2,
                date_coverage=0.2,
                description="Analyst valuation estimate coverage gap.",
            ),
        ]
    }

    report = scout_fields(catalogue, query="analyst estimates")
    assert report["total_fields_scanned"] == 4
    assert report["score_semantics"] == SCORE_SEMANTICS
    assert "not alpha" in report["disclaimer"].lower()
    # Price-volume field does not mention analyst/estimate tokens.
    ids = [item["field_id"] for item in report["fields"]]
    assert "other_category" not in ids
    assert report["fields"][0]["total_score"] >= report["fields"][-1]["total_score"]

    verified = scout_fields(catalogue, verified_only=True)
    assert all(
        item["score_components"]["compatibility_evidence"] == 1.0
        for item in verified["fields"]
    )
    assert "no_compat_field" not in [
        item["field_id"] for item in verified["fields"]
    ]

    covered = scout_fields(catalogue, min_coverage=0.5)
    assert "low_coverage" not in [
        item["field_id"] for item in covered["fields"]
    ]

    under = scout_fields(catalogue, underutilized_only=True)
    assert all(item["underutilized"] for item in under["fields"])

    limited = scout_fields(catalogue, limit=1)
    assert limited["field_count"] == 1

    typed = scout_fields(catalogue, field_type="MATRIX", category="Analyst")
    assert typed["field_count"] == 3


def test_save_scout_results(tmp_path):
    report = scout_fields({"fields": [make_field("f1")]})
    path = save_scout_results(report, tmp_path / "scout.json")
    assert path.exists()
    assert not (tmp_path / "scout.json.tmp").exists()
