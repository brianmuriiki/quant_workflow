import pytest

from brain_research.alpha_research.engine import (
    build_candidate,
    mark_ready_for_review,
    prepare_candidates,
)
from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.fingerprint import simulation_fingerprint
from brain_research.ledger import (
    connect,
    get_events,
    get_experiment,
    list_experiments,
)

OPERATOR_INDEX = load_operator_index(DEFAULT_OPERATORS_PATH)


def field_with_compat(field_id):
    return {
        "id": field_id,
        "dataset_id": "ds",
        "dataset_name": "ds",
        "category": "Analyst",
        "subcategory": "Analyst Estimates",
        "type": "MATRIX",
        "description": "Analyst estimate revision.",
        "compatibility": [{
            "region": "CHN",
            "universe": "TOP2000U",
            "delay": 1,
            "evidence": "observed_field_response",
        }],
    }


def field_catalogue():
    return {"generated_at": "2026-01-01T00:00:00+00:00", "fields": [
        field_with_compat("field_a"),
        field_with_compat("field_b"),
    ]}


def hypothesis(**overrides):
    record = {
        "hypothesis_id": "H-A-1",
        "title": "Analyst estimate revisions: field_a",
        "family_key": "analyst_estimate_revisions",
        "economic_rationale": "Revisions diffuse gradually.",
        "required_fields": ["field_a"],
        "dataset_ids": ["ds"],
        "required_operators": ["ts_zscore", "ts_delta"],
        "region": "CHN",
        "universe": "TOP2000U",
        "delay": 1,
        "decay_proposal": 4,
        "neutralization_proposal": "SUBINDUSTRY",
        "candidate_expression": "ts_zscore(ts_delta(field_a, 20), 252)",
        "research_priority": {"score": 0.8},
    }
    record.update(overrides)
    return record


def test_build_candidate_valid_and_deterministic():
    first = build_candidate(
        hypothesis(), field_catalogue(), OPERATOR_INDEX
    )
    second = build_candidate(
        hypothesis(), field_catalogue(), OPERATOR_INDEX
    )

    assert first["status"] == "validated"
    assert first["rejection_reason"] is None
    assert first["fingerprint"] == second["fingerprint"]
    assert first["fingerprint"] == simulation_fingerprint(
        first["expression"], first["settings"]
    )
    assert first["settings"]["region"] == "CHN"
    assert first["settings"]["delay"] == 1
    assert first["settings"]["decay"] == 4
    assert first["simulation_status"] == "not_submitted"


def test_build_candidate_rejects_missing_compatibility():
    catalogue = field_catalogue()
    catalogue["fields"][0]["compatibility"] = []

    candidate = build_candidate(
        hypothesis(), catalogue, OPERATOR_INDEX
    )
    assert candidate["status"] == "rejected"
    assert "compatibility" in candidate["rejection_reason"]


def test_build_candidate_rejects_missing_operator_and_field():
    candidate = build_candidate(
        hypothesis(
            required_operators=["not_a_real_operator"],
            candidate_expression="not_a_real_operator(field_a)",
        ),
        field_catalogue(),
        OPERATOR_INDEX,
    )
    assert candidate["status"] == "rejected"
    assert any(
        error["code"] == "unknown_operator"
        for error in candidate["validation_errors"]
    )

    missing_field = build_candidate(
        hypothesis(
            required_fields=["field_missing"],
            candidate_expression="ts_zscore(ts_delta(field_missing, 20), 252)",
        ),
        field_catalogue(),
        OPERATOR_INDEX,
    )
    assert missing_field["status"] == "rejected"
    assert any(
        error["code"] == "missing_required_field"
        for error in missing_field["validation_errors"]
    )


def test_prepare_candidates_persists_and_is_idempotent(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    report = {"hypotheses": [
        hypothesis(),
        hypothesis(
            hypothesis_id="H-X-bad",
            candidate_expression="unknown_op(field_a)",
            required_operators=["unknown_op"],
        ),
    ]}

    first = prepare_candidates(
        conn, report, field_catalogue(), OPERATOR_INDEX
    )

    assert first["selected_hypotheses"] == 2
    assert first["created_experiments"] == 2
    assert first["validated_candidates"] == 1
    assert first["rejected_candidates"] == 1
    assert first["simulation_submitted"] is False

    rows = list_experiments(conn)
    assert len(rows) == 2
    statuses = {row["hypothesis_id"]: row["status"] for row in rows}
    assert statuses["H-A-1"] == "validated"
    assert statuses["H-X-bad"] == "rejected"
    assert all(row["simulation_status"] == "not_submitted" for row in rows)
    assert all(row["field_ids"] == ["field_a"] for row in rows)

    rejected_row = next(
        row for row in rows if row["hypothesis_id"] == "H-X-bad"
    )
    assert rejected_row["rejection_reason"]

    second = prepare_candidates(
        conn, report, field_catalogue(), OPERATOR_INDEX
    )
    assert second["created_experiments"] == 0
    assert len(list_experiments(conn)) == 2
    assert all(not item["created"] for item in second["results"])


def test_prepare_candidates_filters_and_limit(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    report = {"hypotheses": [
        hypothesis(hypothesis_id="H-1"),
        hypothesis(
            hypothesis_id="H-2",
            family_key="other_family",
            candidate_expression="rank(field_b)",
            required_fields=["field_b"],
            required_operators=["rank"],
        ),
    ]}

    result = prepare_candidates(
        conn, report, field_catalogue(), OPERATOR_INDEX,
        family_key="other_family",
    )
    assert result["selected_hypotheses"] == 1
    assert result["results"][0]["hypothesis_id"] == "H-2"

    limited = prepare_candidates(
        conn, report, field_catalogue(), OPERATOR_INDEX, limit=1
    )
    assert limited["selected_hypotheses"] == 1


def test_human_review_transition_is_explicit(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    summary = prepare_candidates(
        conn,
        {"hypotheses": [hypothesis()]},
        field_catalogue(),
        OPERATOR_INDEX,
    )
    experiment_id = summary["results"][0]["experiment_id"]

    with pytest.raises(ValueError):
        mark_ready_for_review(conn, experiment_id, "")

    record = mark_ready_for_review(
        conn, experiment_id, "human.reviewer"
    )
    assert record["status"] == "ready_for_review"
    assert record["simulation_status"] == "not_submitted"

    with pytest.raises(ValueError):
        mark_ready_for_review(conn, experiment_id, "human.reviewer")

    events = get_events(conn, experiment_id)
    assert events[-1]["event_type"] == "status_updated"
    assert events[-1]["details"]["authorized_by"] == "human.reviewer"
