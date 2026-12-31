"""Queue and runner tests with fake adapters only (no real BRAIN calls)."""

import json
import shutil
from pathlib import Path

import pytest

from brain_research.alpha_research.engine import build_settings
from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.expression_intelligence.validator import (
    expression_fingerprint,
)
from brain_research.fingerprint import simulation_fingerprint
from brain_research.ledger import (
    add_event,
    add_experiment,
    add_tag,
    connect,
    get_events,
    get_experiment,
    get_tags,
    update_experiment_simulation_info,
    utc_now,
)
from brain_research.simulation.exceptions import (
    AmbiguousSubmissionError,
    AuthenticationExpiredError,
    DuplicateCandidateError,
    LiveConfirmationRequired,
    QueueRejectionError,
    RateLimitError,
    SimulationDisabledError,
    SimulationPolicyError,
    SubmissionLimitError,
)
from brain_research.simulation.policy import SimulationPolicy
from brain_research.simulation.queue import (
    enqueue_experiment,
    get_job,
    is_queue_paused,
    list_jobs,
    pause_queue,
    resume_queue,
    update_job,
)
from brain_research.simulation.results import list_simulation_results
from brain_research.simulation.runner import run_simulations

ROOT = Path(__file__).resolve().parents[1]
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


def field(field_id="field_a", compatible=True):
    return {
        "id": field_id,
        "dataset_id": "ds",
        "dataset_name": "ds",
        "category": "Analyst",
        "subcategory": "Analyst Estimates",
        "type": "MATRIX",
        "description": "Analyst estimate field.",
        "compatibility": [{
            "region": "CHN",
            "universe": "TOP2000U",
            "delay": 1,
            "evidence": "observed_field_response",
        }] if compatible else [],
    }


def catalogue(*fields):
    if not fields:
        fields = (field("field_a"), field("field_b"))
    return {"generated_at": "2026-01-01T00:00:00+00:00", "fields": list(fields)}


def add_candidate(
    conn,
    expression="ts_mean(field_a, 20)",
    *,
    field_ids=("field_a",),
    operator_ids=("ts_mean",),
    settings=None,
    status="validated",
    validation_status="valid",
    hypothesis_id="H-TEST-1",
):
    settings = dict(settings or SETTINGS)
    fingerprint = simulation_fingerprint(expression, settings)
    return add_experiment(
        conn,
        fingerprint,
        expression,
        "Test hypothesis",
        settings["region"],
        settings,
        status=status,
        hypothesis_id=hypothesis_id,
        universe=settings["universe"],
        delay=settings["delay"],
        decay=settings["decay"],
        neutralization=settings["neutralization"],
        expression_fingerprint=expression_fingerprint(expression),
        field_ids=list(field_ids),
        operator_ids=list(operator_ids),
        validation_status=validation_status,
        validation_errors=[],
        simulation_status="not_submitted",
    )


def live_policy(**overrides):
    values = {
        "enabled": True,
        "dry_run": False,
        "max_submissions_per_run": 3,
        "max_submissions_per_day": 20,
        "max_concurrent_simulations": 1,
        "require_validated_expression": True,
        "require_compatible_fields": True,
        "require_unique_fingerprint": True,
        "allow_automatic_submission": True,
        "allow_alpha_submission": False,
        "allow_live_trading": False,
        "polling_interval_seconds": 0.0,
        "max_wait_seconds": 60.0,
    }
    values.update(overrides)
    return SimulationPolicy(**values)


def enabled_policy():
    return live_policy(
        enabled=False,
        dry_run=True,
        allow_automatic_submission=False,
    )


class FakeSubmissionAdapter:
    def __init__(self, outcome=None, error=None):
        self.outcome = outcome
        self.error = error
        self.create_calls = []
        self.request_log = []

    def create_simulation(self, payload):
        self.create_calls.append(payload)
        self.request_log.append({"method": "POST", "url": "/simulations"})
        if self.error is not None:
            raise self.error
        if self.outcome is not None:
            return self.outcome
        return {
            "accepted": True,
            "simulation_id": "sim123",
            "location_url": "https://api.worldquantbrain.com/simulations/sim123",
            "status_code": 201,
            "response_metadata": {
                "status_code": 201,
                "headers": {"location": "/simulations/sim123"},
                "body": None,
            },
        }


def test_enqueue_valid_candidate_and_reject_duplicate(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    policy = enabled_policy()
    cat = catalogue()

    job = enqueue_experiment(
        conn, experiment_id, policy, cat, OPERATOR_INDEX
    )
    assert job["status"] == "queued"
    assert job["request_payload"]["type"] == "REGULAR"
    assert job["request_payload"]["regular"] == "ts_mean(field_a, 20)"
    assert job["request_payload"]["settings"]["region"] == "CHN"
    assert job["request_payload"]["settings"]["language"] == "FASTEXPR"
    assert is_queue_paused(conn) is False
    assert len(list_jobs(conn)) == 1

    with pytest.raises(DuplicateCandidateError):
        enqueue_experiment(conn, experiment_id, policy, cat, OPERATOR_INDEX)
    assert len(list_jobs(conn)) == 1


def test_enqueue_rejects_invalid_expression(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn, expression="ts_mean(field_a, ")
    with pytest.raises(QueueRejectionError):
        enqueue_experiment(
            conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
        )
    assert list_jobs(conn) == []


def test_enqueue_rejects_unknown_field(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(
        conn,
        expression="ts_mean(unknown_field, 20)",
        field_ids=("unknown_field",),
    )
    with pytest.raises(QueueRejectionError) as exc_info:
        enqueue_experiment(
            conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
        )
    assert "unknown" in str(exc_info.value).lower()
    assert list_jobs(conn) == []


def test_enqueue_rejects_incompatible_fields(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    cat = catalogue(field("field_a", compatible=False))
    with pytest.raises(QueueRejectionError) as exc_info:
        enqueue_experiment(
            conn, experiment_id, enabled_policy(), cat, OPERATOR_INDEX
        )
    assert "compatibility" in str(exc_info.value).lower()
    assert list_jobs(conn) == []


def test_enqueue_rejects_unvalidated_experiment(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn, status="draft")
    with pytest.raises(QueueRejectionError):
        enqueue_experiment(
            conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
        )


def test_dry_run_preview_makes_no_network_or_mutation(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    policy = enabled_policy()
    enqueue_experiment(conn, experiment_id, policy, catalogue(), OPERATOR_INDEX)

    result = run_simulations(
        conn,
        policy,
        field_catalogue=catalogue(),
        operator_index=OPERATOR_INDEX,
        dry_run=True,
        max_submissions=1,
    )
    assert result["mode"] == "dry_run"
    assert result["network_calls"] is False
    assert result["submitted_count"] == 0
    assert len(result["plans"]) == 1
    plan = result["plans"][0]
    assert plan["would_submit"] is True
    assert plan["payload"]["type"] == "REGULAR"
    assert plan["payload"]["regular"] == "ts_mean(field_a, 20)"
    assert get_job(conn, 1)["status"] == "queued"


def test_live_submission_requires_enabled_policy(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    enqueue_experiment(
        conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
    )
    adapter = FakeSubmissionAdapter()
    with pytest.raises(SimulationDisabledError):
        run_simulations(
            conn,
            live_policy(enabled=False),
            field_catalogue=catalogue(),
            operator_index=OPERATOR_INDEX,
            adapter=adapter,
            confirm_live=True,
        )
    assert adapter.create_calls == []


def test_live_submission_requires_explicit_confirmation(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    enqueue_experiment(
        conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
    )
    adapter = FakeSubmissionAdapter()
    with pytest.raises(LiveConfirmationRequired):
        run_simulations(
            conn,
            live_policy(),
            field_catalogue=catalogue(),
            operator_index=OPERATOR_INDEX,
            adapter=adapter,
            confirm_live=False,
        )
    assert adapter.create_calls == []


def test_successful_mocked_submission_updates_ledger(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    enqueue_experiment(
        conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
    )
    adapter = FakeSubmissionAdapter()
    result = run_simulations(
        conn,
        live_policy(),
        field_catalogue=catalogue(),
        operator_index=OPERATOR_INDEX,
        adapter=adapter,
        confirm_live=True,
    )
    assert result["mode"] == "live"
    assert result["submitted_count"] == 1
    assert len(adapter.create_calls) == 1
    assert adapter.create_calls[0]["type"] == "REGULAR"

    job = get_job(conn, 1)
    assert job["status"] == "submitted"
    assert job["simulation_id"] == "sim123"
    assert job["submitted_at"]
    record = get_experiment(conn, experiment_id)
    assert record["simulation_status"] == "submitted"
    event_types = [event["event_type"] for event in get_events(conn, experiment_id)]
    assert "simulation_submitted" in event_types


def test_max_submissions_per_run_and_cli_cap(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    first = add_candidate(conn, expression="ts_mean(field_a, 20)")
    second = add_candidate(
        conn,
        expression="ts_mean(field_b, 5)",
        field_ids=("field_b",),
        hypothesis_id="H-TEST-2",
    )
    policy = live_policy(max_submissions_per_run=3, max_concurrent_simulations=2)
    enqueue_experiment(conn, first, policy, catalogue(), OPERATOR_INDEX)
    enqueue_experiment(conn, second, policy, catalogue(), OPERATOR_INDEX)

    adapter = FakeSubmissionAdapter()
    result = run_simulations(
        conn,
        policy,
        field_catalogue=catalogue(),
        operator_index=OPERATOR_INDEX,
        adapter=adapter,
        confirm_live=True,
        max_submissions=1,
    )
    assert result["submitted_count"] == 1
    assert len(adapter.create_calls) == 1
    statuses = [job["status"] for job in list_jobs(conn)]
    assert statuses == ["submitted", "queued"]


def test_concurrency_limit_blocks_second_submission(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    first = add_candidate(conn, expression="ts_mean(field_a, 20)")
    second = add_candidate(
        conn,
        expression="ts_mean(field_b, 5)",
        field_ids=("field_b",),
        hypothesis_id="H-TEST-2",
    )
    policy = live_policy(max_concurrent_simulations=1)
    enqueue_experiment(conn, first, policy, catalogue(), OPERATOR_INDEX)
    enqueue_experiment(conn, second, policy, catalogue(), OPERATOR_INDEX)
    adapter = FakeSubmissionAdapter()

    result = run_simulations(
        conn,
        policy,
        field_catalogue=catalogue(),
        operator_index=OPERATOR_INDEX,
        adapter=adapter,
        confirm_live=True,
    )
    assert result["submitted_count"] == 1
    assert len(adapter.create_calls) == 1
    assert "Concurrent simulation limit" in result["stopped_reason"]


def test_existing_active_job_raises_limit_error(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    policy = live_policy(max_concurrent_simulations=1)
    enqueue_experiment(conn, experiment_id, policy, catalogue(), OPERATOR_INDEX)
    update_job(
        conn,
        1,
        status="submitted",
        submitted_at=utc_now(),
        simulation_id="existing",
    )
    second = add_candidate(
        conn,
        expression="ts_mean(field_b, 5)",
        field_ids=("field_b",),
        hypothesis_id="H-TEST-2",
    )
    enqueue_experiment(conn, second, policy, catalogue(), OPERATOR_INDEX)
    adapter = FakeSubmissionAdapter()
    with pytest.raises(SubmissionLimitError):
        run_simulations(
            conn,
            policy,
            field_catalogue=catalogue(),
            operator_index=OPERATOR_INDEX,
            adapter=adapter,
            confirm_live=True,
        )
    assert adapter.create_calls == []


def test_daily_limit_raises_before_submission(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    first = add_candidate(conn)
    second = add_candidate(
        conn,
        expression="ts_mean(field_b, 5)",
        field_ids=("field_b",),
        hypothesis_id="H-TEST-2",
    )
    policy = live_policy(
        max_submissions_per_day=1,
        max_concurrent_simulations=2,
    )
    enqueue_experiment(conn, first, policy, catalogue(), OPERATOR_INDEX)
    update_job(
        conn,
        1,
        status="completed",
        submitted_at=utc_now(),
        completed_at=utc_now(),
    )
    enqueue_experiment(conn, second, policy, catalogue(), OPERATOR_INDEX)
    adapter = FakeSubmissionAdapter()
    with pytest.raises(SubmissionLimitError):
        run_simulations(
            conn,
            policy,
            field_catalogue=catalogue(),
            operator_index=OPERATOR_INDEX,
            adapter=adapter,
            confirm_live=True,
        )
    assert adapter.create_calls == []


def test_ambiguous_submission_is_not_retried(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    enqueue_experiment(
        conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
    )
    adapter = FakeSubmissionAdapter(
        error=AmbiguousSubmissionError("network timeout")
    )
    with pytest.raises(AmbiguousSubmissionError):
        run_simulations(
            conn,
            live_policy(),
            field_catalogue=catalogue(),
            operator_index=OPERATOR_INDEX,
            adapter=adapter,
            confirm_live=True,
        )
    job = get_job(conn, 1)
    assert job["status"] == "ambiguous"
    assert job["error_code"] == "ambiguous_submission"
    assert get_experiment(conn, experiment_id)["simulation_status"] == "ambiguous"
    assert len(adapter.create_calls) == 1

    second_adapter = FakeSubmissionAdapter()
    result = run_simulations(
        conn,
        live_policy(),
        field_catalogue=catalogue(),
        operator_index=OPERATOR_INDEX,
        adapter=second_adapter,
        confirm_live=True,
    )
    assert second_adapter.create_calls == []
    assert result["submitted_count"] == 0
    assert get_job(conn, 1)["status"] == "ambiguous"


def test_rate_limit_on_submission_stops_without_resubmit(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    enqueue_experiment(
        conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
    )
    adapter = FakeSubmissionAdapter(error=RateLimitError("429", retry_after=5))
    with pytest.raises(RateLimitError):
        run_simulations(
            conn,
            live_policy(),
            field_catalogue=catalogue(),
            operator_index=OPERATOR_INDEX,
            adapter=adapter,
            confirm_live=True,
        )
    job = get_job(conn, 1)
    assert job["status"] == "queued"
    assert job["error_code"] == "rate_limited"
    assert job["submitted_at"] is None
    assert len(adapter.create_calls) == 1


def test_auth_expiration_on_submission_stops_safely(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    enqueue_experiment(
        conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
    )
    adapter = FakeSubmissionAdapter(
        error=AuthenticationExpiredError("session expired")
    )
    with pytest.raises(AuthenticationExpiredError):
        run_simulations(
            conn,
            live_policy(),
            field_catalogue=catalogue(),
            operator_index=OPERATOR_INDEX,
            adapter=adapter,
            confirm_live=True,
        )
    job = get_job(conn, 1)
    assert job["status"] == "queued"
    assert job["error_code"] == "authentication_expired"
    assert job["submitted_at"] is None
    assert len(adapter.create_calls) == 1


def test_queue_pause_resume_blocks_live_submission(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(conn)
    enqueue_experiment(
        conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
    )
    pause_queue(conn, "operator requested")
    assert is_queue_paused(conn) is True

    adapter = FakeSubmissionAdapter()
    result = run_simulations(
        conn,
        live_policy(),
        field_catalogue=catalogue(),
        operator_index=OPERATOR_INDEX,
        adapter=adapter,
        confirm_live=True,
    )
    assert result["queue_paused"] is True
    assert adapter.create_calls == []
    assert get_job(conn, 1)["status"] == "queued"

    resume_queue(conn)
    assert is_queue_paused(conn) is False


def test_op_tag_preservation_on_project_ledger_copy(tmp_path):
    source = ROOT / "experiments" / "brain_research.db"
    copied = tmp_path / "brain_research.db"
    shutil.copy(source, copied)
    conn = connect(copied)

    before = get_experiment(conn, 8)
    events_before = get_events(conn, 8)
    tags = get_tags(conn, 8)
    assert "OP" in tags

    add_tag(conn, 8, "op")
    after = get_experiment(conn, 8)
    assert after["expression"] == before["expression"]
    assert after["fingerprint"] == before["fingerprint"]
    assert after["expression_fingerprint"] == before["expression_fingerprint"]
    assert get_events(conn, 8) == events_before
    assert get_tags(conn, 8).count("OP") == 1
    assert any(
        event["event_type"] == "tagged"
        and event["details"].get("tag") == "op"
        for event in events_before
    )


def test_ledger_simulation_state_persists(tmp_path):
    db_path = tmp_path / "ledger.db"
    conn = connect(db_path)
    experiment_id = add_candidate(conn)
    enqueue_experiment(
        conn, experiment_id, enabled_policy(), catalogue(), OPERATOR_INDEX
    )
    conn.close()

    reopened = connect(db_path)
    job = get_job(reopened, 1)
    assert job is not None
    assert job["status"] == "queued"
    assert job["experiment_id"] == experiment_id
    assert list_simulation_results(reopened) == []
