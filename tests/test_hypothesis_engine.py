import json
from pathlib import Path

from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.expression_intelligence.validator import (
    validate_expression,
)
from brain_research.hypothesis_engine.engine import (
    HYPOTHESIS_FAMILIES,
    generate_hypotheses,
    save_hypotheses,
)

OPERATOR_INDEX = load_operator_index(DEFAULT_OPERATORS_PATH)


def field(
    field_id,
    category,
    subcategory,
    description,
    dataset_id="ds1",
    compatibility=None,
):
    return {
        "id": field_id,
        "dataset_id": dataset_id,
        "dataset_name": dataset_id,
        "category": category,
        "subcategory": subcategory,
        "type": "MATRIX",
        "description": description,
        "coverage": 0.9,
        "date_coverage": 0.9,
        "themes": [],
        "compatibility": compatibility if compatibility is not None else [{
            "region": "CHN",
            "universe": "TOP2000U",
            "delay": 1,
            "evidence": "observed_field_response",
        }],
    }


def full_catalogue():
    return {
        "generated_at": "2026-01-01T00:00:00+00:00",
        "fields": [
            field(
                "analyst_revision_field",
                "Analyst",
                "Analyst Estimates",
                "Analyst estimate revision consensus forecast.",
            ),
            field(
                "analyst_revision_field_2",
                "Analyst",
                "Analyst Estimates",
                "Second analyst estimate revision forecast consensus.",
                dataset_id="ds_analyst_2",
            ),
            field(
                "earnings_eps_field",
                "Analyst",
                "Earnings",
                "Earnings surprise and EPS guidance.",
                dataset_id="ds_earnings",
            ),
            field(
                "earnings_guidance_field",
                "Analyst",
                "Earnings",
                "Earnings guidance surprise and EPS forecast.",
                dataset_id="ds_earnings_2",
            ),
            field(
                "fundamental_quality_field",
                "Fundamental",
                "Fundamental Data",
                "Fundamental cash flow and book value quality.",
                dataset_id="ds_fund",
            ),
            field(
                "fundamental_margin_field",
                "Fundamental",
                "Fundamental Data",
                "Fundamental margin and revenue profit quality.",
                dataset_id="ds_fund_2",
            ),
            field(
                "valuation_field",
                "Fundamental",
                "Valuation Models",
                "Relative valuation multiple and discount.",
                dataset_id="ds_val",
            ),
            field(
                "valuation_multiple_field",
                "Fundamental",
                "Valuation Models",
                "Second relative valuation book value multiple discount.",
                dataset_id="ds_val_2",
            ),
            field(
                "price_momentum_field",
                "Price Volume",
                "Price Volume",
                "Price return momentum technical signal.",
                dataset_id="ds_pv",
            ),
            field(
                "price_trend_field",
                "Price Volume",
                "Price Volume",
                "Price close trend momentum technical signal.",
                dataset_id="ds_pv_2",
            ),
            field(
                "reversal_field",
                "Price Volume",
                "Price Volume",
                "Short-term price return reversal oversold signal.",
                dataset_id="ds_pv_rev",
            ),
            field(
                "reversal_close_field",
                "Price Volume",
                "Price Volume",
                "Close price reversal technical oversold return.",
                dataset_id="ds_pv_rev_2",
            ),
            field(
                "volume_field",
                "Price Volume",
                "Price Volume",
                "Volume liquidity turnover amount.",
                dataset_id="ds_pv_vol",
            ),
            field(
                "liquidity_spread_field",
                "Price Volume",
                "Price Volume",
                "Liquidity turnover spread volume amount.",
                dataset_id="ds_pv_vol_2",
            ),
            field(
                "model_score_field",
                "Model",
                "AI/ML Data",
                "Predictive model score signal prediction.",
                dataset_id="ds_model",
            ),
            field(
                "model_ml_field",
                "Model",
                "AI/ML Data",
                "Machine learning model predictive score signal.",
                dataset_id="ds_model_2",
            ),
            field(
                "sentiment_field",
                "Sentiment",
                "Sentiment",
                "News sentiment opinion score.",
                dataset_id="ds_sent",
            ),
            field(
                "sentiment_social_field",
                "Sentiment",
                "Sentiment",
                "Social news sentiment mood tone.",
                dataset_id="ds_sent_2",
            ),
        ],
    }


def test_all_families_generate_with_full_catalogue():
    report = generate_hypotheses(
        full_catalogue(), OPERATOR_INDEX
    )

    assert report["hypothesis_count"] == len(HYPOTHESIS_FAMILIES)
    assert report["hypothesis_count"] == 10
    assert report["field_rule"]["min_distinct_fields"] == 2
    assert report["field_rule"]["max_distinct_fields"] == 3
    assert all(
        status["status"] == "generated"
        for status in report["family_status"]
    )

    field_ids = {
        f["id"] for f in full_catalogue()["fields"]
    }

    for hypothesis in report["hypotheses"]:
        assert hypothesis["status"] == "hypothesis"
        assert hypothesis["is_validated_alpha"] is False
        assert hypothesis["alpha_validation_status"] == "not_simulated"
        assert hypothesis["economic_rationale"]
        assert hypothesis["required_fields"]
        assert 2 <= len(set(hypothesis["required_fields"])) <= 3
        assert hypothesis["distinct_field_count"] == len(
            set(hypothesis["required_fields"])
        )
        assert hypothesis["field_count_compliant"] is True
        assert set(hypothesis["required_fields"]) <= field_ids
        assert all(
            OPERATOR_INDEX.has(operator)
            for operator in hypothesis["required_operators"]
        )
        assert hypothesis["field_compatibility_evidence"]
        assert hypothesis["known_limitations"]
        assert hypothesis["research_priority"][
            "score_semantics"
        ] == "research_priority_metadata_not_alpha_performance"
        assert hypothesis["neutralization_proposal"]
        assert hypothesis["decay_proposal"] > 0
        assert hypothesis["region"] == "CHN"

        validation = validate_expression(
            hypothesis["candidate_expression"],
            full_catalogue(),
            OPERATOR_INDEX,
            field_count_rule="2_or_3",
        )
        assert validation["valid"] is True
        assert 2 <= validation["distinct_field_count"] <= 3


def test_hypothesis_ids_and_fingerprints_are_deterministic():
    first = generate_hypotheses(full_catalogue(), OPERATOR_INDEX)
    second = generate_hypotheses(full_catalogue(), OPERATOR_INDEX)

    assert [h["hypothesis_id"] for h in first["hypotheses"]] == [
        h["hypothesis_id"] for h in second["hypotheses"]
    ]
    assert [
        h["candidate_expression"] for h in first["hypotheses"]
    ] == [
        h["candidate_expression"] for h in second["hypotheses"]
    ]


def test_single_field_catalogue_is_skipped_under_strict_rule():
    catalogue = {
        "fields": [
            field(
                "only_analyst",
                "Analyst",
                "Analyst Estimates",
                "Analyst estimate revision consensus forecast.",
            )
        ]
    }
    report = generate_hypotheses(catalogue, OPERATOR_INDEX)

    assert report["hypothesis_count"] == 0
    skipped = [
        status for status in report["family_status"]
        if status["status"] == "skipped"
    ]
    assert len(skipped) == len(HYPOTHESIS_FAMILIES)
    assert all(status["reason"] for status in skipped)
    assert any(
        "strict" in (status["reason"] or "")
        or "insufficient" in (status["reason"] or "")
        for status in skipped
    )


def test_unverified_compatibility_fields_are_excluded():
    catalogue = full_catalogue()
    for item in catalogue["fields"]:
        item["compatibility"] = [{
            "region": "ASI",
            "universe": "TOP500",
            "delay": 1,
            "evidence": "observed_field_response",
        }]
    report = generate_hypotheses(catalogue, OPERATOR_INDEX)
    assert report["hypothesis_count"] == 0
    assert all(
        status["status"] == "skipped"
        for status in report["family_status"]
    )


def test_cross_category_requires_two_categories():
    catalogue = {
        "fields": [
            field("a", "Analyst", "Analyst", "Analyst estimate revision"),
            field(
                "b",
                "Analyst",
                "Analyst Estimates",
                "Another analyst estimate revision.",
            ),
        ]
    }
    report = generate_hypotheses(catalogue, OPERATOR_INDEX)
    cross = next(
        status for status in report["family_status"]
        if status["family_code"] == "J"
    )
    assert cross["status"] == "skipped"
    assert "two_categories" in cross["reason"]


def test_generate_uses_only_catalogued_operators():
    class EmptyOperators:
        def names(self):
            return []

        def has(self, name):
            return False

    report = generate_hypotheses(full_catalogue(), EmptyOperators())
    assert report["hypothesis_count"] == 0
    assert all(
        status["reason"] == "no_available_template_operators"
        for status in report["family_status"]
    )


def test_vector_fields_are_reduced_in_generated_hypotheses():
    catalogue = full_catalogue()
    for item in catalogue["fields"]:
        item["type"] = "VECTOR"
    report = generate_hypotheses(catalogue, OPERATOR_INDEX)
    assert report["hypothesis_count"] > 0
    for hypothesis in report["hypotheses"]:
        assert "vec_avg" in hypothesis["required_operators"]
        assert all(
            f"vec_avg({field_id})" in hypothesis["candidate_expression"]
            for field_id in hypothesis["required_fields"]
        )


def test_save_hypotheses(tmp_path):
    report = generate_hypotheses(
        {"fields": []}, OPERATOR_INDEX
    )
    path = save_hypotheses(report, tmp_path / "hypotheses.json")
    assert path.exists()
    loaded = json.loads(path.read_text())
    assert loaded["hypothesis_count"] == 0


def test_generated_hypotheses_use_unique_expressions_and_field_sets():
    report = generate_hypotheses(full_catalogue(), OPERATOR_INDEX)
    expressions = [
        item["candidate_expression"] for item in report["hypotheses"]
    ]
    field_sets = [
        tuple(sorted(set(item["required_fields"])))
        for item in report["hypotheses"]
    ]
    assert len(expressions) == len(set(expressions))
    assert len(field_sets) == len(set(field_sets))
    assert {item["distinct_field_count"] for item in report["hypotheses"]} <= {2, 3}
    assert any(item["distinct_field_count"] == 2 for item in report["hypotheses"])
    assert any(item["distinct_field_count"] == 3 for item in report["hypotheses"])
