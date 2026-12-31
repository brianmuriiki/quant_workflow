import sqlite3

import pytest

from brain_research.ledger import (
    SCHEMA as LEGACY_SCHEMA,
    add_event,
    add_experiment,
    authorize_simulation,
    connect,
    find_by_fingerprint,
    get_events,
    get_experiment,
    list_experiments,
    update_experiment_status,
)


def test_fresh_ledger_creates_extended_schema(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert {"experiments", "experiment_events"} <= tables
    columns = {
        row[1]
        for row in conn.execute("PRAGMA table_info(experiments)")
    }
    assert {
        "hypothesis_id",
        "universe",
        "delay",
        "decay",
        "neutralization",
        "expression_fingerprint",
        "dataset_ids_json",
        "field_ids_json",
        "operator_ids_json",
        "validation_status",
        "rejection_reason",
        "simulation_status",
        "simulation_metrics_json",
        "source_catalogue_version",
        "research_rationale",
    } <= columns


def test_add_experiment_records_fields_and_event(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_experiment(
        conn,
        "fingerprint-1",
        "rank(close)",
        "Momentum hypothesis",
        "CHN",
        {"region": "CHN", "delay": 1},
        status="validated",
        hypothesis_id="H-A-0001",
        universe="TOP2000U",
        delay=1,
        decay=4,
        neutralization="INDUSTRY",
        expression_fingerprint="expr-fp",
        dataset_ids=["pv1"],
        field_ids=["close"],
        operator_ids=["rank"],
        validation_status="valid",
        validation_errors=[],
        simulation_status="not_submitted",
        source_catalogue_version="v1",
        research_rationale="Reason.",
    )

    record = get_experiment(conn, experiment_id)
    assert record["hypothesis_id"] == "H-A-0001"
    assert record["universe"] == "TOP2000U"
    assert record["delay"] == 1
    assert record["decay"] == 4
    assert record["neutralization"] == "INDUSTRY"
    assert record["dataset_ids"] == ["pv1"]
    assert record["field_ids"] == ["close"]
    assert record["operator_ids"] == ["rank"]
    assert record["validation_status"] == "valid"
    assert record["simulation_status"] == "not_submitted"
    assert record["source_catalogue_version"] == "v1"
    assert record["research_rationale"] == "Reason."
    assert record["status"] == "validated"

    events = get_events(conn, experiment_id)
    assert len(events) == 1
    assert events[0]["event_type"] == "experiment_recorded"


def test_duplicate_fingerprint_reuses_record_without_overwrite(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    first_id = add_experiment(
        conn, "fp-1", "rank(close)", "H1", "CHN", {"region": "CHN"},
        status="validated", hypothesis_id="H-1",
    )
    update_experiment_status(conn, first_id, "ready_for_review")

    second_id = add_experiment(
        conn, "fp-1", "rank(open)", "H2", "CHN", {"region": "CHN"},
        status="rejected", hypothesis_id="H-2",
    )

    assert second_id == first_id
    record = get_experiment(conn, first_id)
    assert record["expression"] == "rank(close)"
    assert record["hypothesis_id"] == "H-1"
    assert record["status"] == "ready_for_review"

    event_types = [event["event_type"] for event in get_events(conn, first_id)]
    assert "experiment_recorded" in event_types
    assert "status_updated" in event_types
    assert "duplicate_configuration_observed" in event_types


def test_reproducible_fingerprint_lookup(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    add_experiment(
        conn, "fp-a", "rank(close)", "H", "CHN", {"region": "CHN"}
    )
    assert find_by_fingerprint(conn, "fp-a")["expression"] == "rank(close)"
    assert find_by_fingerprint(conn, "fp-b") is None


def test_status_transitions_and_human_authorization(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_experiment(
        conn, "fp-1", "rank(close)", "H", "CHN", {"region": "CHN"},
        status="validated",
    )

    with pytest.raises(ValueError):
        update_experiment_status(
            conn, experiment_id, "simulation_authorized"
        )

    with pytest.raises(ValueError):
        authorize_simulation(conn, experiment_id, "   ")

    authorized = authorize_simulation(
        conn, experiment_id, "human.researcher", reason="reviewed"
    )
    assert authorized["status"] == "simulation_authorized"
    assert authorized["simulation_status"] == "authorized_not_submitted"

    events = get_events(conn, experiment_id)
    authorization = events[-1]
    assert authorization["event_type"] == "simulation_authorized"
    assert authorization["details"]["submitted"] is False
    assert authorization["details"]["authorized_by"] == "human.researcher"


def test_status_update_preserves_expression_and_records_metrics(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_experiment(
        conn, "fp-1", "rank(close)", "H", "CHN", {"region": "CHN"},
        status="validated",
    )
    original = get_experiment(conn, experiment_id)

    update_experiment_status(
        conn,
        experiment_id,
        "COMPLETED",
        simulation_metrics={"sharpe": 1.2},
        alpha_id="alpha_123",
    )

    updated = get_experiment(conn, experiment_id)
    assert updated["expression"] == original["expression"]
    assert updated["created_at"] == original["created_at"]
    assert updated["fingerprint"] == original["fingerprint"]
    assert updated["simulation_metrics"] == {"sharpe": 1.2}
    assert updated["alpha_id"] == "alpha_123"


def test_list_experiments_filters(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    add_experiment(
        conn, "fp-1", "rank(a)", "H1", "CHN", {"region": "CHN"},
        status="validated", hypothesis_id="H-1",
    )
    add_experiment(
        conn, "fp-2", "rank(b)", "H2", "ASI", {"region": "ASI"},
        status="rejected", hypothesis_id="H-2",
    )

    assert len(list_experiments(conn)) == 2
    assert len(list_experiments(conn, region="CHN")) == 1
    assert len(list_experiments(conn, status="rejected")) == 1
    assert len(list_experiments(conn, hypothesis_id="H-1")) == 1
    assert len(list_experiments(conn, limit=1)) == 1


def test_legacy_schema_migration_preserves_rows(tmp_path):
    path = tmp_path / "legacy.db"
    raw = sqlite3.connect(path)
    raw.executescript(LEGACY_SCHEMA)
    raw.execute(
        "INSERT INTO experiments "
        "(fingerprint, expression, hypothesis, region, settings_json, "
        "status, notes, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "legacy-fp",
            "rank(close)",
            "Legacy hypothesis",
            "CHN",
            json_dumps({"region": "CHN"}),
            "DRAFT",
            "legacy note",
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
        ),
    )
    raw.commit()
    raw.close()

    conn = connect(path)
    rows = list_experiments(conn)
    assert len(rows) == 1
    assert rows[0]["fingerprint"] == "legacy-fp"
    assert rows[0]["expression"] == "rank(close)"
    assert rows[0]["status"] == "DRAFT"
    assert rows[0]["notes"] == "legacy note"
    assert rows[0]["simulation_status"] == "not_submitted"

    new_id = add_experiment(
        conn, "new-fp", "rank(open)", "New", "CHN", {"region": "CHN"},
        status="validated",
    )
    assert new_id > 0
    assert len(list_experiments(conn)) == 2


def json_dumps(value):
    import json
    return json.dumps(value)
