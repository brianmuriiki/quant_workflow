"""Dry-run switch, single instance, daily cap, sync progress, alpha evidence.

All tests are local and mocked; no live BRAIN calls are made.
"""

import json
import os
from dataclasses import replace

import pytest
from test_loop_reliability import Env, PollAdapter, at

import run_autonomous_research as autonomous_cli
import simulation_queue as queue_cli
from brain_research import config as config_module
from brain_research.autonomous.orchestrator import (
    _choose_sync_target,
    acquire_lock,
    release_lock,
    request_stop,
)
from brain_research.brain_api import BrainApiConfig, BrainSimulationAdapter
from brain_research.config import load_config
from brain_research.ledger import get_experiment
from brain_research.simulation.checks import (
    MAX_COMPUTING_SECONDS,
    alphas_awaiting_checks,
    get_submission_check,
    request_submission_checks,
)
from brain_research.simulation.exceptions import (
    AlphaDetailsUnavailableError,
    AuthenticationExpiredError,
    MalformedResponseError,
    PollingNetworkError,
    RateLimitError,
    SimulationDryRunError,
    SimulationPolicyError,
)
from brain_research.simulation.monitor import monitor_jobs
from brain_research.simulation.policy import policy_from_config
from brain_research.simulation.qualification import qualifying_alphas
from brain_research.simulation.queue import (
    get_job,
    validate_candidate_for_simulation,
)
from brain_research.simulation.results import get_result_for_job
from brain_research.synchronization import multi_region


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


# --- BRAIN_DRY_RUN ----------------------------------------------------------

@pytest.mark.parametrize("value, dry", [
    ("true", True), ("1", True), ("typo", True),
    ("false", False), ("0", False), ("", False),
])
def test_dry_run_variable_overrides_live_config(env, monkeypatch, value, dry):
    monkeypatch.setenv("BRAIN_DRY_RUN", value)
    policy = policy_from_config(env.config)
    assert policy.dry_run is dry
    if dry:
        with pytest.raises(SimulationDryRunError, match="BRAIN_DRY_RUN"):
            policy.require_live_submission_allowed()
    else:
        policy.require_live_submission_allowed()


def test_dry_run_variable_never_enables_live_runs(env, monkeypatch):
    env.config["simulation_policy"]["dry_run"] = True
    monkeypatch.setenv("BRAIN_DRY_RUN", "false")
    assert policy_from_config(env.config).dry_run is True


def test_dry_run_is_read_from_env_file_unless_environment_is_set(
    env, monkeypatch, tmp_path
):
    (tmp_path / ".env").write_text("BRAIN_DRY_RUN=true\n")
    monkeypatch.setattr(config_module, "ROOT", tmp_path)
    monkeypatch.delenv("BRAIN_DRY_RUN")
    assert policy_from_config(env.config).dry_run is True
    monkeypatch.setenv("BRAIN_DRY_RUN", "false")
    assert policy_from_config(env.config).dry_run is False


# --- One running instance ---------------------------------------------------

def test_second_instance_leaves_the_running_one_alone(env, tmp_path):
    status, lock = tmp_path / "status.json", tmp_path / "run.lock"
    lock.write_text(json.dumps({"pid": os.getppid()}))
    request_stop(status, reason="please stop")
    before = status.read_text()

    summary = env.run(PollAdapter({}), max_iterations=1)

    assert summary["state"] == "lock_held" and summary["lock_error"]
    assert status.read_text() == before
    assert (tmp_path / "stop.flag").exists()
    assert json.loads(lock.read_text())["pid"] == os.getppid()
    assert not (tmp_path / "events.jsonl").exists()


def test_stale_lock_is_replaced_and_released(tmp_path):
    lock = tmp_path / "run.lock"
    for content in (json.dumps({"pid": 2**22 + 1}), "not json"):
        lock.write_text(content)
        acquire_lock(lock)
        assert json.loads(lock.read_text())["pid"] == os.getpid()
    release_lock(lock)
    assert list(tmp_path.iterdir()) == []


def test_command_reports_a_held_lock(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(
        autonomous_cli, "run_autonomous",
        lambda *a, **k: {"state": "lock_held", "lock_error": "held by PID 1"},
    )
    assert autonomous_cli.main([
        "--db", str(tmp_path / "ledger.db"), "run", "--dry-run", "--once"
    ]) == 1
    captured = capsys.readouterr()
    assert "held by PID 1" in captured.err and "Dry run" in captured.out


# --- Daily cap --------------------------------------------------------------

def test_daily_cap_collects_running_jobs_before_stopping(env):
    env.policy = replace(env.policy, max_submissions_per_day=1)
    first, second = env.job(0, status="queued"), env.job(2, status="queued")
    env.config["autonomous"]["queued_candidate_buffer"] = 0

    class SlowAdapter(PollAdapter):
        def get_simulation(self, location_or_id):
            finished = len(self.polled) >= 3
            self.behaviour = {} if finished else {
                str(location_or_id).rsplit("/", 1)[-1]: "running"
            }
            return super().get_simulation(location_or_id)

    summary = env.run(SlowAdapter({}), max_iterations=20)

    assert summary["state"] == "limit_reached"
    assert "Daily submission limit" in summary["stop_reason"]
    assert get_job(env.conn, first)["status"] == "completed"
    assert get_job(env.conn, second)["status"] == "queued"


# --- Catalogue sync progress ------------------------------------------------

def test_sync_works_through_every_dataset(monkeypatch, tmp_path):
    target = {"region": "CHN", "universe": "TOP2000U", "delay": 1}
    path = tmp_path / "fields.json"
    names = ["a", "b", "c", "d", "e"]
    monkeypatch.setattr(multi_region, "ingest_datasets", lambda **_: {
        "datasets": [
            {"id": n, "compatibility": [{**target, "evidence": "api"}]}
            for n in names
        ],
    })
    calls = []

    def ingest(**kwargs):
        name = kwargs["dataset_id"]
        calls.append(name)
        data = json.loads(path.read_text()) if path.exists() else {}
        # "a" never completes; it must not keep the others waiting.
        data.setdefault("ingestion_state", {})[f"CHN_TOP2000U_D1/{name}"] = {
            "configuration_complete": name != "a",
            "last_updated": at(len(calls)),
        }
        path.write_text(json.dumps(data))
        return data

    monkeypatch.setattr(multi_region, "ingest_fields", ingest)

    def sync(**kwargs):
        calls.clear()
        multi_region.synchronize_configurations(
            None, "https://api.example.com", [target], status_path=None,
            field_catalogue_path=path, max_datasets_per_configuration=2,
            **kwargs,
        )
        return list(calls)

    assert [sync(), sync(), sync(), sync()] == [
        ["a", "b"], ["c", "d"], ["e", "a"], ["a"]
    ]
    assert len(sync(refresh=True)) == 2


def test_region_without_fields_does_not_block_the_rotation():
    plan = [
        {"region": r, "universe": "U", "delay": 1} for r in ("A", "B", "C")
    ]
    catalogue = {"fields": [{"compatibility": plan[1:]}]}  # A stays empty
    cursor, chosen = 0, []
    for _ in range(6):
        target, cursor = _choose_sync_target(plan, {}, catalogue, cursor)
        chosen.append(target["region"])
    assert chosen == ["A", "A", "A", "A", "B", "C"]


# --- Submission checks and out-of-sample evidence ---------------------------

PENDING = [
    {"name": "LOW_SHARPE", "result": "PASS", "value": 2.5, "limit": 1.58},
    {"name": "SELF_CORRELATION", "result": "PENDING"},
    {"name": "PROD_CORRELATION", "result": "PENDING"},
    {"name": "REGULAR_SUBMISSION", "result": "PENDING"},
]


def decided(self_result="PASS", prod_result="PASS"):
    return [
        {"name": "SELF_CORRELATION", "result": self_result, "value": 0.3},
        {"name": "PROD_CORRELATION", "result": prod_result, "value": 0.4},
    ]


class EvidenceAdapter(PollAdapter):
    """Adapter that returns pending checks and a test period."""

    def __init__(self, answers=(), test=None, checks=PENDING):
        super().__init__({})
        self.answers = list(answers)
        self.test = {"sharpe": 1.5} if test is None else test
        self.checks = checks
        self.requested = []

    def get_alpha(self, alpha_id):
        alpha = super().get_alpha(alpha_id)
        alpha["body"]["is"]["checks"] = self.checks
        alpha["body"]["test"] = self.test
        return alpha

    def get_alpha_checks(self, alpha_id):
        self.requested.append(alpha_id)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"alpha_id": alpha_id, "checks": answer}


@pytest.fixture
def strict(env):
    env.policy = replace(
        env.policy, require_correlation_checks=True, test_period="P1Y"
    )
    return env


def finish(env, adapter, n=0):
    job = env.job(n)
    monitor_jobs(env.conn, adapter, env.policy, env.filters, once=True)
    return get_result_for_job(env.conn, job)["alpha_id"]


def test_alpha_qualifies_only_after_checks_pass(strict):
    adapter = EvidenceAdapter([decided()])
    alpha = finish(strict, adapter)
    assert qualifying_alphas(strict.conn, strict.policy) == []
    assert alphas_awaiting_checks(strict.conn, strict.policy) == [alpha]

    outcome = request_submission_checks(strict.conn, adapter, strict.policy)

    assert outcome["status"] == "completed"
    [found] = qualifying_alphas(strict.conn, strict.policy)
    assert found["alpha_id"] == alpha
    assert found["metrics"]["self_correlation"] == 0.3
    assert found["test_sharpe"] == 1.5
    assert found["pending_platform_checks"] == ["REGULAR_SUBMISSION"]
    # Asked once, and the stored simulation result is untouched.
    assert request_submission_checks(
        strict.conn, adapter, strict.policy
    ) is None
    raw = strict.conn.execute(
        "SELECT raw_alpha_json FROM simulation_results"
    ).fetchone()[0]
    assert json.loads(raw)["is"]["checks"] == PENDING


def test_failed_correlation_is_decided_and_not_asked_again(strict):
    adapter = EvidenceAdapter([decided(self_result="FAIL")])
    finish(strict, adapter)
    request_submission_checks(strict.conn, adapter, strict.policy)
    assert alphas_awaiting_checks(strict.conn, strict.policy) == []
    status = strict.conn.execute(
        "SELECT status FROM submission_checks"
    ).fetchone()[0]
    assert status == "completed"


def test_production_correlation_matters_only_when_listed(strict):
    adapter = EvidenceAdapter([decided()[:1]], checks=PENDING[:2])
    finish(strict, adapter)
    request_submission_checks(strict.conn, adapter, strict.policy)
    assert len(qualifying_alphas(strict.conn, strict.policy)) == 1


@pytest.mark.parametrize("test_block", [
    {"sharpe": 1.0}, {"sharpe": None}, {}, "unavailable"
])
def test_weak_or_missing_test_period_blocks_without_spending_a_request(
    strict, test_block
):
    adapter = EvidenceAdapter(test=test_block)
    finish(strict, adapter)
    assert request_submission_checks(
        strict.conn, adapter, strict.policy
    ) is None
    assert adapter.requested == []
    assert qualifying_alphas(strict.conn, strict.policy) == []


def test_unfinished_check_waits_as_told_then_gives_up(strict):
    computing = AlphaDetailsUnavailableError("computing", retry_after=40)
    adapter = EvidenceAdapter([computing, PENDING, computing])
    alpha = finish(strict, adapter)

    def ask(seconds):
        return request_submission_checks(
            strict.conn, adapter, strict.policy, now=at(seconds)
        )

    assert ask(0)["status"] == "computing"
    assert ask(39) is None
    assert ask(40)["status"] == "computing"
    assert ask(MAX_COMPUTING_SECONDS)["status"] == "failed"
    assert ask(2 * MAX_COMPUTING_SECONDS) is None
    assert len(adapter.requested) == 3
    assert get_submission_check(strict.conn, alpha)["last_error"]


def test_repeated_errors_stop_and_recheck_command_retries(strict, capsys):
    adapter = EvidenceAdapter([
        PollingNetworkError("reset"), MalformedResponseError("HTTP 404"),
        PollingNetworkError("reset"), decided(),
    ])
    alpha = finish(strict, adapter)
    statuses = [
        request_submission_checks(
            strict.conn, adapter, strict.policy, now=at(n * 100)
        )["status"]
        for n in range(3)
    ]
    assert statuses == ["computing", "computing", "failed"]
    command = ["--db", str(strict.db), "recheck", "--alpha-id", alpha]
    assert queue_cli.main(command) == 0
    assert queue_cli.main(command) == 1  # nothing left to reset
    assert request_submission_checks(
        strict.conn, adapter, strict.policy
    )["status"] == "completed"


@pytest.mark.parametrize("error, state", [
    (RateLimitError("429"), "rate_limited"),
    (AuthenticationExpiredError("401"), "auth_expired"),
])
def test_loop_stops_when_the_check_is_refused(
    strict, monkeypatch, error, state
):
    monkeypatch.setattr(
        "brain_research.autonomous.orchestrator._recover_adapter",
        lambda *_: None,
    )
    strict.job(0)
    queued = strict.job(2, status="queued")
    summary = strict.run(EvidenceAdapter([error]), max_iterations=3)
    assert summary["state"] == state
    assert get_job(strict.conn, queued)["status"] == "queued"


def test_loop_reaches_its_target_through_checks(strict):
    strict.policy = replace(strict.policy, max_qualifying_alphas=1)
    strict.job(0)
    summary = strict.run(EvidenceAdapter([decided()] * 9), max_iterations=3)
    assert summary["state"] == "target_reached"


def test_daily_cap_waits_for_requested_checks(strict):
    strict.policy = replace(strict.policy, max_submissions_per_day=0)
    strict.config["autonomous"]["queued_candidate_buffer"] = 0
    strict.job(0)
    strict.job(2, status="queued")
    # The first answer is not ready, and the test clock does not advance.
    adapter = EvidenceAdapter([
        AlphaDetailsUnavailableError("computing", retry_after=40)
    ])
    summary = strict.run(adapter, max_iterations=4)
    assert summary["stop_reason"] == "max_iterations_reached"


def test_test_period_is_sent_without_changing_the_fingerprint(env):
    job = get_job(env.conn, env.job(0, status="queued"))
    record = get_experiment(env.conn, job["experiment_id"])

    def report(policy):
        return validate_candidate_for_simulation(
            record, policy, env.catalogue, env.operators,
            regional_report=env.regional,
        )

    plain, tested = report(env.policy), report(
        replace(env.policy, test_period="P1Y")
    )
    assert "testPeriod" not in plain["payload"]["settings"]
    assert tested["valid"]
    assert tested["payload"]["settings"]["testPeriod"] == "P1Y"
    assert tested["candidate_fingerprint"] == job["candidate_fingerprint"]


@pytest.mark.parametrize("value, ok", [
    ("P1Y", True), ("p1y6m", True), ("P0Y0M0D", True), ("", True),
    ("P", False), ("1 year", False),
])
def test_test_period_format(env, value, ok):
    env.config["simulation_policy"]["test_period"] = value
    if ok:
        policy_from_config(env.config)
    else:
        with pytest.raises(SimulationPolicyError, match="test_period"):
            policy_from_config(env.config)


def test_project_config_requires_both_kinds_of_evidence():
    policy = policy_from_config(load_config())
    assert policy.require_correlation_checks
    assert (policy.test_period, policy.min_test_sharpe) == ("P1Y", 1.0)


# --- Check endpoint ---------------------------------------------------------

class Session:
    def __init__(self, status=200, body=None, headers=None):
        self.reply = type("Reply", (), {
            "status_code": status, "headers": headers or {}, "text": "",
            "json": lambda _: body,
        })()
        self.urls = []

    def get(self, url, timeout=None):
        self.urls.append(url)
        return self.reply


def check(session, alpha="abc"):
    return BrainSimulationAdapter(
        BrainApiConfig(base_url="https://api.example.com", dry_run=False),
        session,
    ).get_alpha_checks(alpha)


def test_check_endpoint_reads_checks():
    session = Session(body={"is": {"checks": decided()}})
    assert check(session)["checks"] == decided()
    assert session.urls == ["https://api.example.com/alphas/abc/check"]


@pytest.mark.parametrize("reply, error", [
    ({"headers": {"Retry-After": "5"}}, AlphaDetailsUnavailableError),
    ({"status": 429}, RateLimitError),
    ({"status": 401}, AuthenticationExpiredError),
    ({"status": 404}, MalformedResponseError),
    ({"body": {"detail": "no"}}, MalformedResponseError),
    ({"body": {"is": {"checks": []}}}, MalformedResponseError),
])
def test_check_endpoint_errors(reply, error):
    with pytest.raises(error):
        check(Session(**reply))


def test_check_endpoint_rejects_bad_ids():
    session = Session()
    with pytest.raises(MalformedResponseError):
        check(session, "abc/submit")
    assert session.urls == []
