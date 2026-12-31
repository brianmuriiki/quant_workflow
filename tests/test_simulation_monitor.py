"""Monitoring, result ingestion, classification and feedback tests (mocked)."""

import json

import pytest

from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.expression_intelligence.validator import (
    expression_fingerprint,
)
from brain_research.fingerprint import simulation_fingerprint
from brain_research.ledger import (
    add_experiment,
    connect,
    get_events,
    get_experiment,
    update_experiment_simulation_info,
    utc_now,
)
from brain_research.simulation.exceptions import (
    AlphaDetailsUnavailableError,
    AuthenticationExpiredError,
    PollingNetworkError,
    RateLimitError,
)
from brain_research.simulation.feedback import (
    generate_research_feedback,
    summarize_simulation_results,
)
from brain_research.simulation.monitor import (
    monitor_job,
    monitor_jobs,
    poll_once,
)
from brain_research.simulation.policy import ResearchFilters, SimulationPolicy
from brain_research.simulation.queue import (
    enqueue_experiment,
    get_job,
    update_job,
)
from brain_research.simulation.results import (
    extract_alpha_metrics,
    get_result_for_job,
    list_simulation_results,
)

OPERATOR_INDEX = load_operator_index(DEFAULT_OPERATORS_PATH)

SETTINGS = {
    "language": "FASTEXPR",
    "instrumentType": "EQUITY",
    "region": "CHN",
    "universe": "TOP2000U",
    "delay": 1,
    "decay": 4,
    "neutralization": "SUBINDUSTRY",
}


def catalogue():
    return {
        "generated_at": "2026-01-01T00:00:00+00:00",
        "fields": [{
            "id": "field_a",
            "dataset_id": "ds",
            "type": "MATRIX",
            "description": "Analyst estimate field.",
            "compatibility": [{
                "region": "CHN",
                "universe": "TOP2000U",
                "delay": 1,
                "evidence": "observed_field_response",
            }],
        }],
    }


def policy(**overrides):
    values = {
        "enabled": False,
        "dry_run": True,
        "max_submissions_per_run": 3,
        "max_submissions_per_day": 20,
        "max_concurrent_simulations": 1,
        "require_validated_expression": True,
        "require_compatible_fields": True,
        "require_unique_fingerprint": True,
        "allow_automatic_submission": False,
        "allow_alpha_submission": False,
        "allow_live_trading": False,
        "polling_interval_seconds": 0.0,
        "max_wait_seconds": 60.0,
    }
    values.update(overrides)
    return SimulationPolicy(**values)


def submitted_job(conn, expression="ts_mean(field_a, 20)"):
    settings = dict(SETTINGS)
    fingerprint = simulation_fingerprint(expression, settings)
    experiment_id = add_experiment(
        conn,
        fingerprint,
        expression,
        "Test hypothesis",
        settings["region"],
        settings,
        status="validated",
        hypothesis_id="H-MONITOR-1",
        universe=settings["universe"],
        delay=settings["delay"],
        decay=settings["decay"],
        neutralization=settings["neutralization"],
        expression_fingerprint=expression_fingerprint(expression),
        field_ids=["field_a"],
        operator_ids=["ts_mean"],
        validation_status="valid",
        validation_errors=[],
        simulation_status="not_submitted",
    )
    enqueue_experiment(
        conn, experiment_id, policy(), catalogue(), OPERATOR_INDEX
    )
    update_job(
        conn,
        1,
        status="submitted",
        simulation_id="sim123",
        location_url="https://api.worldquantbrain.com/simulations/sim123",
        submitted_at=utc_now(),
    )
    update_experiment_simulation_info(
        conn, experiment_id, simulation_status="submitted"
    )
    return experiment_id, 1


def pending(retry_after=0.0, progress=0.5):
    return {
        "simulation_id": "sim123",
        "status": "SIMULATING",
        "terminal": False,
        "retry_after": retry_after,
        "progress": progress,
        "body": {"progress": progress},
        "response_metadata": {
            "status_code": 200,
            "headers": {"retry-after": str(retry_after)},
        },
    }


def complete(alpha_id="alpha1", status="COMPLETE"):
    return {
        "simulation_id": "sim123",
        "status": status,
        "terminal": True,
        "retry_after": None,
        "progress": 1.0,
        "body": {"status": status, "alpha": alpha_id},
        "response_metadata": {"status_code": 200, "headers": {}},
    }


def failure(status="FAIL", message="Invalid operator in expression"):
    return {
        "simulation_id": "sim123",
        "status": status,
        "terminal": True,
        "retry_after": None,
        "progress": 1.0,
        "body": {
            "status": status,
            "message": message,
            "location": {"property": "regular", "line": 1},
        },
        "response_metadata": {"status_code": 200, "headers": {}},
    }


def alpha_response(
    sharpe=3.4,
    fitness=2.3,
    turnover=0.12,
    returns=0.2,
    drawdown=0.05,
    checks=None,
):
    is_block = {
        "sharpe": sharpe,
        "fitness": fitness,
        "turnover": turnover,
        "returns": returns,
        "drawdown": drawdown,
        "checks": checks if checks is not None else [
            {"name": "LOW_SHARPE", "result": "PASS", "value": sharpe},
        ],
    }
    return {
        "alpha_id": "alpha1",
        "body": {"id": "alpha1", "status": "UNSUBMITTED", "is": is_block},
        "response_metadata": {"status_code": 200, "headers": {}},
    }


class FakeMonitorAdapter:
    def __init__(self, sim_responses=None, alpha_responses=None):
        self.sim_responses = list(sim_responses or [])
        self.alpha_responses = list(alpha_responses or [])
        self.sim_calls = []
        self.alpha_calls = []

    def get_simulation(self, location):
        self.sim_calls.append(location)
        item = self.sim_responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def get_alpha(self, alpha_id):
        self.alpha_calls.append(alpha_id)
        item = self.alpha_responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_async_polling_collects_result_and_classifies(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[pending(retry_after=0), complete("alpha1")],
        alpha_responses=[alpha_response()],
    )
    outcome = monitor_job(
        conn,
        job_id,
        adapter,
        policy(),
        ResearchFilters(),
        sleep_fn=lambda seconds: None,
    )
    assert outcome["status"] == "completed"
    assert outcome["terminal"] is True
    assert len(adapter.sim_calls) == 2
    assert adapter.alpha_calls == ["alpha1"]

    result = outcome["result"]
    assert result["classification"] == "PROMISING"
    assert result["alpha_id"] == "alpha1"
    assert result["metrics"]["sharpe"] == 3.4
    assert result["metrics"]["fitness"] == 2.3
    assert result["metrics"]["turnover"] == 0.12
    assert result["metrics"]["self_correlation"] is None
    assert "self_correlation" in result["missing_metrics"]
    assert result["expression"] == "ts_mean(field_a, 20)"
    assert result["region"] == "CHN"
    assert result["delay"] == 1
    assert result["neutralization"] == "SUBINDUSTRY"

    job = get_job(conn, job_id)
    assert job["status"] == "completed"
    assert job["poll_count"] == 2
    record = get_experiment(conn, experiment_id)
    assert record["simulation_status"] == "promising"
    assert record["alpha_id"] == "alpha1"
    assert record["simulation_metrics"]["sharpe"] == 3.4
    event_types = [event["event_type"] for event in get_events(conn, experiment_id)]
    assert "simulation_completed" in event_types


def test_polling_429_stops_and_preserves_job(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    _, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[RateLimitError("429", retry_after=3)]
    )
    with pytest.raises(RateLimitError):
        monitor_job(
            conn, job_id, adapter, policy(), ResearchFilters(),
            sleep_fn=lambda seconds: None,
        )
    job = get_job(conn, job_id)
    assert job["status"] == "submitted"
    assert "RateLimitError" in job["last_poll_error"]
    assert list_simulation_results(conn) == []
    assert len(adapter.sim_calls) == 1


def test_polling_auth_expiration_stops_and_preserves_job(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    _, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[AuthenticationExpiredError("expired")]
    )
    with pytest.raises(AuthenticationExpiredError):
        monitor_jobs(conn, adapter, policy(), ResearchFilters())
    job = get_job(conn, job_id)
    assert job["status"] == "submitted"
    assert "AuthenticationExpiredError" in job["last_poll_error"]
    assert list_simulation_results(conn) == []


def test_polling_network_timeout_keeps_job_resumable(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id, job_id = submitted_job(conn)
    failing = FakeMonitorAdapter(
        sim_responses=[PollingNetworkError("connection reset")]
    )
    summary = monitor_jobs(
        conn, failing, policy(), ResearchFilters(),
    )
    assert summary["stopped_by"] == "network_error"
    assert summary["outcomes"][0]["status"] == "network_error"
    job = get_job(conn, job_id)
    assert job["status"] == "submitted"
    assert "PollingNetworkError" in job["last_poll_error"]
    assert list_simulation_results(conn) == []

    resumed = FakeMonitorAdapter(
        sim_responses=[complete("alpha1")],
        alpha_responses=[alpha_response()],
    )
    outcome = monitor_job(
        conn, job_id, resumed, policy(), ResearchFilters(),
        sleep_fn=lambda seconds: None,
    )
    assert outcome["status"] == "completed"
    assert get_job(conn, job_id)["status"] == "completed"
    assert get_experiment(conn, experiment_id)["alpha_id"] == "alpha1"


def test_terminal_simulation_failure_is_error_result(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[failure("FAIL", "Invalid operator in expression")],
    )
    outcome = monitor_job(
        conn, job_id, adapter, policy(), ResearchFilters(),
        sleep_fn=lambda seconds: None,
    )
    assert outcome["status"] == "failed"
    result = outcome["result"]
    assert result["classification"] == "ERROR"
    assert "Invalid operator in expression" in result["error_message"]
    assert result["metrics"]["sharpe"] is None
    assert result["available_metrics"] == []
    assert adapter.alpha_calls == []
    job = get_job(conn, job_id)
    assert job["status"] == "failed"
    assert job["error_code"] == "fail"
    assert get_experiment(conn, experiment_id)["simulation_status"] == "error"
    event_types = [event["event_type"] for event in get_events(conn, experiment_id)]
    assert "simulation_failed" in event_types


def test_duplicate_result_prevention(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    _, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[complete("alpha1")],
        alpha_responses=[alpha_response()],
    )
    first = monitor_job(
        conn, job_id, adapter, policy(), ResearchFilters(),
        sleep_fn=lambda seconds: None,
    )
    assert first["status"] == "completed"
    result_id = first["result"]["id"]

    no_call_adapter = FakeMonitorAdapter()
    second = poll_once(
        conn, job_id, no_call_adapter, policy(), ResearchFilters()
    )
    assert second["already_terminal"] is True
    assert second["network_calls"] is False
    assert second["result"]["id"] == result_id
    assert no_call_adapter.sim_calls == []
    assert no_call_adapter.alpha_calls == []
    assert len(list_simulation_results(conn)) == 1
    assert get_result_for_job(conn, job_id)["id"] == result_id


def test_missing_metrics_are_not_fabricated(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    _, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[complete("alpha1")],
        alpha_responses=[{
            "alpha_id": "alpha1",
            "body": {"id": "alpha1", "is": {"sharpe": 2.5, "turnover": 0.1}},
            "response_metadata": {},
        }],
    )
    outcome = monitor_job(
        conn, job_id, adapter, policy(), ResearchFilters(),
        sleep_fn=lambda seconds: None,
    )
    result = outcome["result"]
    assert result["classification"] == "NEEDS_IMPROVEMENT"
    assert result["metrics"]["sharpe"] == 2.5
    assert result["metrics"]["turnover"] == 0.1
    assert result["metrics"]["fitness"] is None
    assert result["metrics"]["returns"] is None
    assert result["metrics"]["drawdown"] is None
    assert "fitness" in result["missing_metrics"]
    assert "returns" in result["missing_metrics"]
    assert "drawdown" in result["missing_metrics"]


def test_negative_sharpe_is_rejected(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    _, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[complete("alpha1")],
        alpha_responses=[alpha_response(sharpe=-0.5, fitness=2.5, turnover=0.1)],
    )
    outcome = monitor_job(
        conn, job_id, adapter, policy(), ResearchFilters(),
        sleep_fn=lambda seconds: None,
    )
    assert outcome["result"]["classification"] == "REJECTED"


def test_alpha_details_unavailable_stays_pending_then_completes(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    _, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[complete("alpha1"), complete("alpha1")],
        alpha_responses=[
            AlphaDetailsUnavailableError("computing", retry_after=0),
            alpha_response(),
        ],
    )
    first = poll_once(conn, job_id, adapter, policy(), ResearchFilters())
    assert first["status"] == "pending"
    assert first["alpha_id"] == "alpha1"
    assert get_job(conn, job_id)["status"] == "running"
    assert "AlphaDetailsUnavailableError" in get_job(conn, job_id)["last_poll_error"]
    assert list_simulation_results(conn) == []

    second = poll_once(conn, job_id, adapter, policy(), ResearchFilters())
    assert second["status"] == "completed"
    assert second["result"]["classification"] == "PROMISING"
    assert len(adapter.sim_calls) == 2
    assert len(adapter.alpha_calls) == 2


def test_ambiguous_job_is_never_polled(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    _, job_id = submitted_job(conn)
    update_job(conn, job_id, status="ambiguous", error_code="ambiguous_submission")
    adapter = FakeMonitorAdapter()
    outcome = monitor_job(
        conn, job_id, adapter, policy(), ResearchFilters(), once=True
    )
    assert outcome["status"] == "ambiguous"
    assert outcome["requires_review"] is True
    assert outcome["network_calls"] is False
    assert adapter.sim_calls == []


def test_result_collection_persists_across_reconnect(tmp_path):
    db_path = tmp_path / "ledger.db"
    conn = connect(db_path)
    experiment_id, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[complete("alpha1")],
        alpha_responses=[alpha_response()],
    )
    outcome = monitor_job(
        conn, job_id, adapter, policy(), ResearchFilters(),
        sleep_fn=lambda seconds: None,
    )
    result_id = outcome["result"]["id"]
    conn.close()

    reopened = connect(db_path)
    results = list_simulation_results(reopened)
    assert len(results) == 1
    assert results[0]["id"] == result_id
    assert results[0]["classification"] == "PROMISING"
    assert results[0]["alpha_id"] == "alpha1"
    assert get_job(reopened, job_id)["status"] == "completed"
    record = get_experiment(reopened, experiment_id)
    assert record["alpha_id"] == "alpha1"
    assert record["simulation_metrics"]["sharpe"] == 3.4


def test_feedback_is_linked_to_recorded_evidence(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    empty = generate_research_feedback(conn, ResearchFilters())
    assert empty["summary"]["total_results"] == 0
    assert empty["recommendations"][0]["code"] == "no_simulation_evidence"

    experiment_id, job_id = submitted_job(conn)
    adapter = FakeMonitorAdapter(
        sim_responses=[complete("alpha1")],
        alpha_responses=[alpha_response()],
    )
    outcome = monitor_job(
        conn, job_id, adapter, policy(), ResearchFilters(),
        sleep_fn=lambda seconds: None,
    )
    result_id = outcome["result"]["id"]

    summary = summarize_simulation_results(conn, ResearchFilters())
    assert summary["classification_counts"]["PROMISING"] == 1
    assert summary["metric_summary"]["sharpe"]["count"] == 1
    assert summary["metric_summary"]["sharpe"]["mean"] == 3.4
    assert summary["metric_summary"]["self_correlation"]["count"] == 0
    assert summary["metric_summary"]["self_correlation"]["mean"] is None

    feedback = generate_research_feedback(conn, ResearchFilters())
    promising = [
        item for item in feedback["recommendations"]
        if item["code"] == "promising_candidates_require_robustness_review"
    ]
    assert len(promising) == 1
    assert promising[0]["evidence_result_ids"] == [result_id]
    assert promising[0]["evidence_experiment_ids"] == [experiment_id]
    assert any(
        item["code"] == "metric_coverage_gap"
        for item in feedback["recommendations"]
    )
    assert "out-of-sample" in promising[0]["message"].lower()


def test_extract_alpha_metrics_handles_checks_without_fabrication():
    extracted = extract_alpha_metrics({
        "is": {
            "sharpe": 3.1,
            "checks": [
                {"name": "SELF_CORRELATION", "result": "PASS", "value": 0.42},
                {"name": "PROD_CORRELATION", "result": "PENDING"},
            ],
        }
    })
    assert extracted["metrics"]["sharpe"] == 3.1
    assert extracted["metrics"]["self_correlation"] == 0.42
    assert extracted["metrics"]["production_correlation"] is None
    assert extracted["metrics"]["fitness"] is None
    assert "fitness" in extracted["missing_metrics"]
    assert "production_correlation" in extracted["missing_metrics"]
