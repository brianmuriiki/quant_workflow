import json
from pathlib import Path

import pytest

from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    OperatorIndex,
    load_operator_index,
    parse_definition,
)
from brain_research.expression_intelligence.templates import (
    available_templates,
    field_term,
    render_template,
)
from brain_research.expression_intelligence.validator import (
    expression_fingerprint,
    validate_expression,
)

ROOT = Path(__file__).resolve().parents[1]


def make_field_catalogue():
    return {
        "fields": [
            {
                "id": "field_a",
                "dataset_id": "analyst10",
                "category": "Analyst",
                "subcategory": "Analyst Estimates",
                "type": "MATRIX",
                "description": "Analyst estimate field.",
                "compatibility": [{
                    "region": "CHN",
                    "universe": "TOP2000U",
                    "delay": 1,
                    "evidence": "observed_field_response",
                }],
            },
            {
                "id": "field_b",
                "dataset_id": "fundamental6",
                "category": "Fundamental",
                "subcategory": "Fundamental Data",
                "type": "MATRIX",
                "description": "Fundamental field.",
                "compatibility": [],
            },
            {
                "id": "vector_field",
                "dataset_id": "other",
                "category": "Model",
                "subcategory": "AI/ML Data",
                "type": "VECTOR",
                "description": "Vector field.",
                "compatibility": [],
            },
        ]
    }


def operator_index():
    return load_operator_index(DEFAULT_OPERATORS_PATH)


def test_operator_catalogue_summary_and_parsing():
    index = operator_index()
    summary = index.summary()

    assert summary["operator_count"] == 103
    assert "+" not in index.entries
    assert index.has("add")
    assert index.has("ts_zscore")
    assert index.has("group_neutralize")
    assert summary["duplicate_names"] == []
    assert summary["family_counts"]["time_series"] >= 30
    assert summary["family_counts"]["regression"] >= 1
    assert summary["family_counts"]["decay"] >= 1
    assert summary["family_counts"]["filtering"] >= 1

    add = index.get("add")
    assert add["signature"]["min_args"] == 2
    assert add["signature"]["max_args"] == 3

    multiply = index.get("multiply")
    assert multiply["signature"]["variadic"] is True
    assert multiply["signature"]["max_args"] is None

    bucket = index.get("bucket")
    assert "range" in bucket["signature"]["named_params"]
    assert "buckets" in bucket["signature"]["named_params"]

    parsed = parse_definition("demo", "demo(x, y, scale = 1)")
    assert parsed["min_args"] == 2
    assert parsed["max_args"] == 3
    assert "scale" in parsed["named_params"]


def test_validate_valid_expression():
    result = validate_expression(
        "rank(ts_zscore(field_a, 60))",
        make_field_catalogue(),
        operator_index(),
    )
    assert result["valid"] is True
    assert result["errors"] == []
    assert result["expression"] == "rank(ts_zscore(field_a, 60))"
    assert result["operators"] == ["rank", "ts_zscore"]
    assert result["fields"] == ["field_a"]
    assert result["operator_count"] == 2
    assert result["field_details"][0]["dataset_id"] == "analyst10"
    assert result["fingerprint"] == expression_fingerprint(
        "rank( ts_zscore( field_a, 60 ) )"
    )


def test_fingerprint_deterministic_and_distinct():
    first = expression_fingerprint("rank(field_a)")
    second = expression_fingerprint("rank( field_a )")
    third = expression_fingerprint("rank(field_b)")
    assert first == second
    assert first != third


def test_unknown_operator_and_field():
    result = validate_expression(
        "rankk(unknown_field)",
        make_field_catalogue(),
        operator_index(),
    )
    assert result["valid"] is False
    codes = {error["code"] for error in result["errors"]}
    assert "unknown_operator" in codes
    assert "unknown_field" in codes
    assert result["unknown_operators"] == ["rankk"]
    assert "unknown_field" in result["unknown_fields"]


def test_wrong_arity_and_unknown_named_argument():
    result = validate_expression(
        "ts_zscore(field_a, 20, bogus=1)",
        make_field_catalogue(),
        operator_index(),
    )
    assert result["valid"] is False
    codes = {error["code"] for error in result["errors"]}
    assert "unknown_named_argument" in codes

    missing = validate_expression(
        "ts_zscore(field_a)",
        make_field_catalogue(),
        operator_index(),
    )
    assert missing["valid"] is False
    assert any(
        error["code"] == "wrong_argument_count"
        for error in missing["errors"]
    )

    too_many = validate_expression(
        "rank(field_a, 1, 2, 3)",
        make_field_catalogue(),
        operator_index(),
    )
    assert too_many["valid"] is False


def test_syntax_errors_are_structured():
    result = validate_expression(
        "rank(field_a",
        make_field_catalogue(),
        operator_index(),
    )
    assert result["valid"] is False
    assert result["errors"][0]["code"] == "syntax_error"

    empty = validate_expression(
        "   ",
        make_field_catalogue(),
        operator_index(),
    )
    assert empty["valid"] is False
    assert empty["errors"][0]["code"] == "empty_expression"


def test_symbols_map_to_catalogue_operators_without_inflating_count():
    result = validate_expression(
        "-ts_zscore(field_a, 20) + rank(field_b)",
        make_field_catalogue(),
        operator_index(),
    )
    assert result["valid"] is True
    assert "add" in result["symbol_operators"]
    assert result["unary_symbols"] == ["unary_negation"]
    assert "+" not in result["operators"]
    assert "unary_negation" not in result["operators"]
    assert result["operators"] == ["add", "rank", "ts_zscore"]
    assert result["operator_families"]["arithmetic"] >= 1


def test_group_expression_and_platform_identifiers():
    result = validate_expression(
        "group_neutralize(rank(field_a), subindustry)",
        make_field_catalogue(),
        operator_index(),
    )
    assert result["valid"] is True
    assert result["platform_identifiers"] == ["subindustry"]
    assert result["unknown_fields"] == []


def test_constants_and_logical_expression():
    result = validate_expression(
        "trade_when(rank(field_a) > 0, field_a, false)",
        make_field_catalogue(),
        operator_index(),
    )
    assert result["valid"] is True
    assert "false" in result["constants_used"]
    assert "greater" in result["symbol_operators"]
    assert "trade_when" in result["operators"]


@pytest.mark.parametrize("group", ["subindustry", "industry", "sector", "market"])
def test_grouping_keyword_in_catalogue_is_not_a_data_field(group):
    catalogue = make_field_catalogue()
    catalogue["fields"].append({
        "id": group,
        "dataset_id": "pv1",
        "type": "GROUP",
        "compatibility": [{
            "region": "USA",
            "universe": "TOP3000",
            "delay": 1,
            "evidence": "verified_api",
        }],
    })
    result = validate_expression(
        f"group_neutralize(add(rank(field_a), rank(field_b)), {group})",
        catalogue,
        operator_index(),
        field_count_rule="2_or_3",
    )
    assert result["valid"] is True
    assert result["fields"] == ["field_a", "field_b"]
    assert result["distinct_field_count"] == 2
    assert result["platform_identifiers"] == [group]


@pytest.mark.parametrize("expression", [
    "vector_field",
    "rank(vector_field)",
    "rank(-vector_field)",
    "rank(field_a + vector_field)",
    "ts_delta(ts_mean(vector_field, 5), 5)",
    "vector_neut(field_a, vector_field)",
    "add(vec_avg(vector_field), vector_field)",
    "trade_when(field_a > 0, vector_field, -1)",
])
def test_unreduced_vector_field_is_rejected(expression):
    result = validate_expression(
        expression, make_field_catalogue(), operator_index()
    )
    assert result["valid"] is False
    assert [e["code"] for e in result["errors"]] == ["vector_field_not_reduced"]


@pytest.mark.parametrize("expression", [
    "rank(vec_avg(vector_field))",
    "ts_delta(vec_sum(vector_field), 5)",
    "add(vec_avg(vector_field), field_a)",
])
def test_reduced_vector_field_is_accepted(expression):
    result = validate_expression(
        expression, make_field_catalogue(), operator_index()
    )
    assert result["valid"] is True
    assert "vector_field" in result["fields"]


def test_field_term_reduces_only_vector_fields():
    assert field_term({"id": "v", "type": "VECTOR"}, {"vec_avg"}) == "vec_avg(v)"
    assert field_term({"id": "v", "type": "VECTOR"}, {"rank"}) == "v"
    assert field_term({"id": "m", "type": "MATRIX"}, {"vec_avg"}) == "m"


def test_matrix_field_in_vector_operator_stays_advisory():
    matrix_to_vector = validate_expression(
        "vec_sum(field_a)",
        make_field_catalogue(),
        operator_index(),
    )
    assert matrix_to_vector["valid"] is True
    assert any(
        warning["code"] == "field_type_advisory"
        for warning in matrix_to_vector["warnings"]
    )


def test_templates_only_use_catalogued_operators():
    index = operator_index()
    templates = available_templates(
        "analyst_estimate_revisions", index.names()
    )
    assert templates
    rendered = render_template(
        templates[0], field_a="field_a", field_b="field_b"
    )
    result = validate_expression(
        rendered,
        make_field_catalogue(),
        index,
        field_count_rule="2_or_3",
    )
    assert result["valid"] is True
    assert result["distinct_field_count"] == 2

    unavailable = available_templates(
        "analyst_estimate_revisions", ["rank"]
    )
    assert unavailable == []


def test_external_signature_parse_with_custom_index():
    index = OperatorIndex([
        {
            "name": "fake_op",
            "category": "Time Series",
            "definition": "fake_op(x, d, mode = 1)",
        }
    ])
    assert index.get("fake_op")["signature"]["min_args"] == 2
    result = validate_expression(
        "fake_op(field_a, 5, mode=2)",
        make_field_catalogue(),
        index,
    )
    assert result["valid"] is True


def test_strict_field_count_rule_accepts_two_or_three_and_rejects_others():
    catalogue = make_field_catalogue()
    index = operator_index()
    field_ids = ["field_a", "field_b", "vector_field"]

    one = validate_expression(
        "rank(field_a)", catalogue, index, field_count_rule="2_or_3"
    )
    assert one["valid"] is False
    assert any(
        error["code"] == "insufficient_distinct_fields"
        for error in one["errors"]
    )

    duplicate_reference = validate_expression(
        "add(rank(field_a), rank(field_a))",
        catalogue,
        index,
        field_count_rule="2_or_3",
    )
    assert duplicate_reference["valid"] is False
    assert duplicate_reference["distinct_field_count"] == 1

    two = validate_expression(
        "add(rank(field_a), rank(field_b))",
        catalogue,
        index,
        field_count_rule="2_or_3",
    )
    assert two["valid"] is True
    assert two["distinct_field_count"] == 2
    assert two["field_count_compliant"] is True

    three = validate_expression(
        "add(add(rank(field_a), rank(field_b)), rank(vec_avg(vector_field)))",
        catalogue,
        index,
        field_count_rule="2_or_3",
    )
    assert three["valid"] is True
    assert three["distinct_field_count"] == 3

    four = validate_expression(
        "add(add(rank(field_a), rank(field_b)), add(rank(vec_avg(vector_field)), rank(field_a)))",
        catalogue,
        index,
        field_count_rule="2_or_3",
    )
    # field_a repeated does not count twice; still 3 distinct fields.
    assert four["distinct_field_count"] == 3
    assert four["valid"] is True
