"""Loop recovery tests: stuck jobs, interrupted runs, sync stops, reconcile.

All tests are local and mocked; no live BRAIN calls are made.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from test_autonomous_engine import (  # also puts scripts/ on sys.path
    OPERATORS,
    FakeAutonomousAdapter,
    _add_valid_exp,
    _fixture_catalogue,
    _fixture_config,
    _fixture_regional,
)

import simulation_queue as queue_cli
from brain_research.autonomous.orchestrator import run_autonomous
from brain_research.expression_intelligence.operators import OperatorIndex
from brain_research.ingestion.datasets import (
    DatasetAuthenticationError,
    DatasetIngestionError,
    DatasetRateLimitError,
)
from brain_research.ingestion.fields import FieldRateLimitError
from brain_research.ledger import connect, get_events, get_experiment
from brain_research.simulation import monitor
from brain_research.simulation.exceptions import (
    AuthenticationExpiredError,
    PollingNetworkError,
    RateLimitError,
)
from brain_research.simulation.monitor import (
    monitor_jobs,
    poll_once,
    release_stalled_jobs,
)
from brain_research.simulation.policy import ResearchFilters, policy_from_config
from brain_research.simulation.queue import (
    enqueue_experiment,
    get_job,
    reconcile_job,
    submission_usage,
    update_job,
)
from brain_research.simulation.results import list_simulation_results
from brain_research.synchronization import multi_region

START = datetime(2027, 1, 1, tzinfo=timezone.utc)
LIMIT = 3600


def at(seconds):
    return (START + timedelta(seconds=seconds)).isoformat()


class Env:
    def __init__(self, tmp_path):
        self.config = _fixture_config(tmp_path)
        self.policy = policy_from_config(self.config)
        self.catalogue = _fixture_catalogue()
        self.operators = OperatorIndex(OPERATORS)
        self.regional = _fixture_regional()
        self.db = tmp_path / "ledger.db"
        self.conn = connect(self.db)
        self.filters = ResearchFilters()

    def job(self, n, status="submitted", **fields):
        names = [f"chn_rev_{n}", f"chn_rev_{n + 1}"]
        experiment = _add_valid_exp(
            self.conn, f"add(rank({names[0]}), rank({names[1]}))", names
        )
        job = enqueue_experiment(
            self.conn, experiment, self.policy, self.catalogue,
            self.operators, regional_report=self.regional,
        )
        if status != "queued":
            fields = {
                "simulation_id": f"sim-{n}", "submitted_at": at(0), **fields
            }
        return update_job(self.conn, job["id"], status=status, **fields)["id"]

    def run(self, adapter, **kwargs):
        return run_autonomous(
            self.conn, self.config, self.policy,
            field_catalogue=self.catalogue, operator_index=self.operators,
            regional_report=self.regional, adapter=adapter,
            sleep_fn=lambda _: None, **kwargs,
        )

    def active(self):
        return submission_usage(self.conn, self.policy)["active_jobs"]


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


class PollAdapter(FakeAutonomousAdapter):
    """Adapter whose poll result is chosen per simulation ID."""

    def __init__(self, behaviour):
        super().__init__()
        self.behaviour = behaviour
        self.polled = []

    def get_simulation(self, location_or_id):
        sim_id = str(location_or_id).rsplit("/", 1)[-1]
        self.polled.append(sim_id)
        outcome = self.behaviour.get(sim_id, "complete")
        if isinstance(outcome, Exception):
            raise outcome
        if outcome == "running":
            return {
                "status": None, "terminal": False, "retry_after": 5.0,
                "progress": 0.1, "response_metadata": {"status_code": 200},
            }
        return super().get_simulation(location_or_id)


def http_error(code):
    return PollingNetworkError(f"HTTP {code}", metadata={"status_code": code})


# --- Stuck jobs -------------------------------------------------------------

def test_stalled_job_frees_its_slot_without_inventing_a_result(env):
    job = env.job(0)
    poll_once(env.conn, job, PollAdapter({"sim-0": "running"}), env.policy,
              env.filters, now=at(LIMIT + 1))
    assert env.active() == 1

    assert release_stalled_jobs(env.conn, LIMIT) == [job]

    row = get_job(env.conn, job)
    assert (row["status"], row["error_code"]) == ("failed", "stalled")
    assert env.active() == 0
    assert list_simulation_results(env.conn) == []
    events = get_events(env.conn, row["experiment_id"])
    assert events[-1]["event_type"] == "simulation_stalled"


def test_job_within_limit_or_with_limit_disabled_is_kept(env):
    job = env.job(0)
    poll_once(env.conn, job, PollAdapter({"sim-0": "running"}), env.policy,
              env.filters, now=at(LIMIT))
    assert release_stalled_jobs(env.conn, LIMIT) == []
    assert release_stalled_jobs(env.conn, 0) == []
    assert get_job(env.conn, job)["status"] == "running"


def test_job_not_polled_since_the_deadline_is_kept(env):
    """After downtime a finished simulation must be polled, not discarded."""
    job = env.job(0)
    poll_once(env.conn, job, PollAdapter({"sim-0": "running"}), env.policy,
              env.filters, now=at(60))
    assert release_stalled_jobs(env.conn, LIMIT, now=at(10 * LIMIT)) == []
    never_polled = env.job(2)
    assert release_stalled_jobs(env.conn, LIMIT, now=at(10 * LIMIT)) == []
    assert get_job(env.conn, never_polled)["status"] == "submitted"


@pytest.mark.parametrize("error, released", [
    (http_error(404), True),
    (http_error(500), False),
    (PollingNetworkError("connection reset"), False),
    (RateLimitError("429", metadata={"status_code": 429}), False),
    (AuthenticationExpiredError("401", metadata={"status_code": 401}), False),
])
def test_only_answers_about_the_job_count_towards_stalling(
    env, error, released
):
    job = env.job(0)
    poll_once(env.conn, job, PollAdapter({"sim-0": "running"}), env.policy,
              env.filters, now=at(60))
    with pytest.raises(type(error)):
        poll_once(env.conn, job, PollAdapter({"sim-0": error}), env.policy,
                  env.filters, now=at(LIMIT + 1))
    assert bool(release_stalled_jobs(env.conn, LIMIT)) is released


def test_broken_job_does_not_keep_later_jobs_from_being_polled(env):
    jobs = [env.job(n) for n in (0, 2, 4)]
    adapter = PollAdapter({"sim-0": http_error(404)})
    for _ in range(2):
        monitor_jobs(env.conn, adapter, env.policy, env.filters, once=True)
    assert [get_job(env.conn, j)["status"] for j in jobs] == [
        "submitted", "completed", "completed"
    ]


def test_loop_releases_stalled_jobs_and_keeps_submitting(env):
    stuck = [env.job(n) for n in range(4)]
    for job in stuck:
        update_job(env.conn, job, status="running",
                   last_polled_at=at(LIMIT + 1))
    queued = env.job(4, status="queued")
    summary = env.run(
        PollAdapter({f"sim-{n}": "running" for n in range(4)}),
        max_iterations=1,
    )
    assert summary["state"] == "stopped"
    assert all(
        get_job(env.conn, j)["error_code"] == "stalled" for j in stuck
    )
    assert get_job(env.conn, queued)["status"] == "submitted"


# --- Interrupted result ingestion -------------------------------------------

@pytest.mark.parametrize("step", [
    "update_experiment_simulation_info", "add_event", "update_job"
])
@pytest.mark.parametrize("final_status, job_status, event", [
    ("COMPLETE", "completed", "simulation_completed"),
    ("FAIL", "failed", "simulation_failed"),
])
def test_interrupted_ingestion_is_finished_on_next_poll(
    env, monkeypatch, step, final_status, job_status, event
):
    job = env.job(0)
    adapter = PollAdapter({})
    complete = adapter.get_simulation("sim-0")
    adapter.get_simulation = lambda _: {**complete, "status": final_status}
    real = getattr(monitor, step)

    def crash(*args, **kwargs):
        if step != "update_job" or "status" in kwargs:
            raise KeyboardInterrupt
        return real(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(monitor, step, crash)
        with pytest.raises(KeyboardInterrupt):
            poll_once(env.conn, job, adapter, env.policy, env.filters)
    assert env.active() == 1

    def no_network(_):
        raise AssertionError("stored result must not be fetched again")

    adapter.get_simulation = no_network
    outcome = poll_once(env.conn, job, adapter, env.policy, env.filters)

    assert outcome["status"] == job_status and outcome["terminal"]
    row = get_job(env.conn, job)
    assert row["status"] == job_status and row["completed_at"]
    assert env.active() == 0
    assert len(list_simulation_results(env.conn)) == 1
    experiment = get_experiment(env.conn, row["experiment_id"])
    if final_status == "COMPLETE":
        assert experiment["alpha_id"] == outcome["result"]["alpha_id"]
        assert experiment["simulation_metrics"]["sharpe"] == 2.5
    else:
        assert experiment["simulation_status"] == "error"
    types = [e["event_type"] for e in get_events(env.conn, row["experiment_id"])]
    assert types.count(event) == 1


# --- Catalogue sync stops ---------------------------------------------------

@pytest.mark.parametrize("kind, state", [
    ("rate_limited", "rate_limited"), ("auth_expired", "auth_expired")
])
def test_loop_stops_before_submitting_when_sync_is_refused(
    env, monkeypatch, kind, state
):
    monkeypatch.setattr(
        "brain_research.autonomous.orchestrator._recover_adapter",
        lambda *_: None,
    )
    env.config["autonomous"]["sync_enabled"] = True
    queued = env.job(0, status="queued")
    summary = env.run(
        PollAdapter({}), max_iterations=3,
        sync_fn=lambda: {"stopped_reason": "refused", "stopped_kind": kind},
    )
    assert summary["state"] == state
    assert get_job(env.conn, queued)["status"] == "queued"


def test_loop_logs_other_sync_errors_and_continues(env, tmp_path):
    env.config["autonomous"]["sync_enabled"] = True
    queued = env.job(0, status="queued")
    env.run(
        PollAdapter({}), max_iterations=1,
        sync_fn=lambda: {"stopped_reason": "HTTP 500", "stopped_kind": "error"},
    )
    assert get_job(env.conn, queued)["status"] == "submitted"
    events = [
        json.loads(line)["event_type"]
        for line in (tmp_path / "events.jsonl").read_text().splitlines()
    ]
    assert "sync_error" in events and "sync_cycle" not in events


@pytest.mark.parametrize("stage, error, kind", [
    ("ingest_datasets", DatasetRateLimitError("x"), "rate_limited"),
    ("ingest_datasets", DatasetAuthenticationError("x"), "auth_expired"),
    ("ingest_datasets", DatasetIngestionError("x"), "error"),
    ("ingest_fields", FieldRateLimitError("x"), "rate_limited"),
])
def test_sync_report_says_why_it_stopped(monkeypatch, stage, error, kind):
    target = {"region": "CHN", "universe": "TOP2000U", "delay": 1}

    def refuse(**_):
        raise error

    monkeypatch.setattr(multi_region, "ingest_datasets", lambda **_: {
        "datasets": [{
            "id": "ds", "compatibility": [{**target, "evidence": "api"}]
        }],
    })
    monkeypatch.setattr(multi_region, stage, refuse)
    report = multi_region.synchronize_configurations(
        None, "https://api.example.com", [target], status_path=None
    )
    assert report["stopped_kind"] == kind


# --- Reconciling unclear submissions ----------------------------------------

def test_accepted_submission_resumes_polling(env):
    job = env.job(0, status="ambiguous", simulation_id=None)
    row = reconcile_job(env.conn, job, simulation_id="real-1")
    assert (row["status"], row["simulation_id"]) == ("submitted", "real-1")
    assert row["submitted_at"] == at(0)
    monitor_jobs(env.conn, PollAdapter({}), env.policy, env.filters, once=True)
    assert get_job(env.conn, job)["status"] == "completed"


def test_submission_that_never_arrived_is_requeued_and_submitted(env):
    job = env.job(0, status="ambiguous", simulation_id=None)
    blocked = env.run(PollAdapter({}), max_iterations=1)
    assert blocked["state"] == "blocked_ambiguous"
    assert "reconcile" in blocked["stop_reason"]

    row = reconcile_job(env.conn, job, not_accepted=True)
    assert row["status"] == "queued" and row["submitted_at"] is None
    env.run(PollAdapter({}), max_iterations=1)
    assert get_job(env.conn, job)["status"] == "submitted"


def test_abandoned_submission_unblocks_the_loop_and_is_never_resent(env):
    job = env.job(0, status="ambiguous", simulation_id=None)
    reconcile_job(env.conn, job, abandon=True)
    summary = env.run(PollAdapter({}), max_iterations=2)
    assert summary["state"] != "blocked_ambiguous"
    row = get_job(env.conn, job)
    assert (row["status"], row["error_code"]) == ("failed", "abandoned")


def test_stalled_job_can_only_resume_its_own_simulation(env):
    job = env.job(0, status="failed", error_code="stalled",
                  last_polled_at=at(LIMIT + 1))
    for choice in ({"not_accepted": True}, {"abandon": True},
                   {"simulation_id": "other"}):
        with pytest.raises(ValueError, match="sim-0"):
            reconcile_job(env.conn, job, **choice)
    assert reconcile_job(
        env.conn, job, simulation_id="sim-0"
    )["status"] == "submitted"
    # It gets a fresh poll before it can be released again.
    assert release_stalled_jobs(env.conn, LIMIT) == []


def test_reconcile_rejects_unsafe_requests(env):
    running = env.job(0)
    unclear = env.job(2, status="ambiguous", simulation_id=None)
    with pytest.raises(ValueError, match="only ambiguous or stalled"):
        reconcile_job(env.conn, running, not_accepted=True)
    with pytest.raises(ValueError, match="exactly one"):
        reconcile_job(env.conn, unclear)
    with pytest.raises(ValueError, match="exactly one"):
        reconcile_job(env.conn, unclear, simulation_id="a", abandon=True)
    with pytest.raises(ValueError, match="already belongs"):
        reconcile_job(env.conn, unclear, simulation_id="sim-0")
    with pytest.raises(ValueError, match="Invalid simulation id"):
        reconcile_job(env.conn, unclear, simulation_id="../alphas")
    assert get_job(env.conn, unclear)["status"] == "ambiguous"


def test_reconcile_command(env, capsys):
    job = env.job(0, status="ambiguous", simulation_id=None)
    base = ["--db", str(env.db), "reconcile", "--job-id", str(job)]
    with pytest.raises(SystemExit):
        queue_cli.main(base)
    assert queue_cli.main([*base, "--accepted", "real-1"]) == 0
    assert f"Job {job} is now submitted." in capsys.readouterr().out
    assert queue_cli.main([*base, "--abandon"]) == 1
