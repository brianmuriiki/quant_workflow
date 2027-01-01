"""Hypothesis optimization inside the autonomous loop (offline, mocked)."""

from dataclasses import replace

import pytest
from test_autonomous_engine import _make_field
from test_loop_reliability import Env
from test_loop_safety import EvidenceAdapter

from brain_research.autonomous import orchestrator
from brain_research.hypothesis_optimization.hypothesis_registry import (
    HypothesisRegistry,
)
from brain_research.hypothesis_optimization.loop import (
    HypothesisOptions,
    options_from_config,
    run_hypothesis_step,
)
from brain_research.ledger import get_experiment
from brain_research.simulation.monitor import monitor_jobs
from brain_research.simulation.queue import get_job, list_jobs, update_job

OPTIONS = HypothesisOptions(enabled=True)
PASS = [
    {"name": "LOW_SHARPE", "result": "PASS"},
    {"name": "SELF_CORRELATION", "result": "PASS", "value": 0.3},
    {"name": "PROD_CORRELATION", "result": "PASS", "value": 0.3},
]


@pytest.fixture
def env(tmp_path):
    env = Env(tmp_path)
    # Fields verified in both regions, so regional tests are possible.
    env.catalogue["fields"] = []
    for i in range(8):
        field = _make_field(
            f"shared_{i}", f"ds{i % 3}", "CHN", "TOP2000U",
            category=["Analyst", "Fundamental", "Model"][i % 3],
        )
        field["compatibility"] += _make_field(
            "x", "x", "ASI", "MINVOL1M"
        )["compatibility"]
        field["underutilized"] = i % 2 == 0
        env.catalogue["fields"].append(field)
    env.registry = HypothesisRegistry(env.conn)
    return env


def step(env, slots=4, options=OPTIONS):
    return run_hypothesis_step(
        env.conn, env.policy, options, field_catalogue=env.catalogue,
        operator_index=env.operators, regional_report=env.regional, slots=slots,
    )


def finish(env, *, sharpe, fitness=1.5, test=None, checks=PASS):
    """Complete every open job with the given result."""
    adapter = EvidenceAdapter(test=test, checks=checks)
    adapter.sharpe, adapter.fitness = sharpe, fitness
    for job in list_jobs(env.conn):
        if job["status"] == "queued":
            update_job(
                env.conn, job["id"], status="submitted",
                simulation_id=f"s{job['id']}", submitted_at="2027-01-01T00:00:00+00:00",
            )
    monitor_jobs(env.conn, adapter, env.policy, env.filters, once=True)
    assert not [j for j in list_jobs(env.conn) if j["status"] != "completed"]


def stages(result):
    return [item["stage"] for item in result["queued"]]


def test_first_step_queues_new_hypotheses_through_the_shared_queue(env):
    result = step(env)
    assert stages(result) == ["initial"] * 4
    assert len({item["hypothesis_id"] for item in result["queued"]}) == 2
    for item in result["queued"]:
        job = get_job(env.conn, item["job_id"])
        experiment = get_experiment(env.conn, job["experiment_id"])
        assert job["status"] == "queued"
        assert experiment["hypothesis_id"] == item["hypothesis_id"]
        assert experiment["research_rationale"]


def test_new_hypotheses_vary_in_pattern_and_mix_datasets(env):
    for _ in range(6):
        step(env)
        finish(env, sharpe=0.1)
    hypotheses = env.registry.list_hypotheses()
    assert len({h["field_mix_pattern"] for h in hypotheses}) >= 2
    assert all(len(h["dataset_ids"]) >= 2 for h in hypotheses[:3])


def test_open_candidates_stay_within_the_share(env):
    assert step(env, slots=3)["candidates_enqueued"] == 3
    assert step(env, slots=3)["candidates_enqueued"] == 1
    assert step(env, slots=3)["candidates_enqueued"] == 0
    assert step(env, slots=0)["candidates_enqueued"] == 0


def test_weak_hypotheses_are_dropped_after_their_initial_expressions(env):
    first = step(env, slots=1)["queued"][0]["hypothesis_id"]
    for _ in range(12):
        finish(env, sharpe=0.1, fitness=0.1)
        step(env)
    hypothesis = env.registry.get_hypothesis(first)
    records = env.registry.list_experiments(first)
    assert hypothesis["status"] == "EXHAUSTED"
    assert "without a qualifying alpha" in hypothesis["exhaustion_reason"]
    assert {r["stage"] for r in records} == {"initial"}


def test_promising_result_is_repaired_and_compared(env):
    step(env, slots=1)
    finish(env, sharpe=1.5, fitness=0.6)
    result = step(env)
    assert result["results_processed"] == 1
    assert stages(result)[0] == "repair"
    finish(env, sharpe=2.0, fitness=0.9)
    step(env)
    compared = [
        r for r in env.registry.list_repairs() if r["repaired_sharpe"] is not None
    ]
    assert compared
    for repair in compared:
        assert (repair["parent_sharpe"], repair["repaired_sharpe"]) == (1.5, 2.0)
        assert repair["improved"]


def test_repair_budget_is_respected(env):
    options = replace(OPTIONS, max_repairs=1)
    first = step(env, slots=1, options=options)["queued"][0]["hypothesis_id"]
    for _ in range(4):
        finish(env, sharpe=1.5, fitness=0.6)
        step(env, options=options)
    tested = [
        r for r in env.registry.list_repairs(first) if r["repaired_experiment_id"]
    ]
    assert len(tested) == 1


def test_qualifying_alpha_is_tested_in_the_other_region(env):
    step(env, slots=1)
    [first] = env.registry.list_experiments()
    finish(env, sharpe=2.5)
    result = step(env)
    assert "cross_region" in stages(result)
    [row] = env.registry.list_cross_region(first["hypothesis_id"])
    tested = get_experiment(env.conn, row["experiment_id"])
    assert row["status"] == "QUEUED"
    assert {first["region"], tested["region"]} == {"CHN", "ASI"}
    assert tested["expression"] == first["expression"]

    finish(env, sharpe=2.4)
    step(env)
    [row] = env.registry.list_cross_region(first["hypothesis_id"])
    assert (row["status"], row["sharpe"]) == ("PASSED", 2.4)


@pytest.mark.parametrize("options", [
    replace(OPTIONS, cross_region=False), replace(OPTIONS, max_cross_region=0),
])
def test_regional_tests_can_be_turned_off(env, options):
    step(env, slots=1, options=options)
    finish(env, sharpe=2.5)
    assert "cross_region" not in stages(step(env, options=options))


def test_failing_the_test_period_is_not_ready_or_tested_elsewhere(env):
    env.policy = replace(env.policy, test_period="P1Y")
    step(env, slots=1)
    finish(env, sharpe=2.5, test={"sharpe": 0.1})
    result = step(env)
    [hypothesis] = [h for h in env.registry.list_hypotheses() if h["best_sharpe"]]
    assert hypothesis["status"] != "SUBMISSION_READY"
    assert hypothesis["submission_eligibility"] != "SUBMISSION_ELIGIBLE"
    assert "cross_region" not in stages(result)


def test_qualified_hypothesis_stops_using_simulations(env):
    """Some BRAIN checks stay pending, so it may never be marked ready."""
    options = replace(OPTIONS, cross_region=False, region_agnostic=False)
    checks = [*PASS, {"name": "REGULAR_SUBMISSION", "result": "PENDING"}]
    first = step(env, slots=1, options=options)["queued"][0]["hypothesis_id"]
    for _ in range(3):
        finish(env, sharpe=2.5, checks=checks)
        step(env, options=options)
    assert len(env.registry.list_experiments(first)) == 1
    hypothesis = env.registry.get_hypothesis(first)
    assert hypothesis["status"] == "EXHAUSTED"
    assert hypothesis["exhaustion_reason"].startswith("Qualifying alpha found")


def test_failed_regional_test_keeps_a_ready_hypothesis_ready(env):
    step(env, slots=1)
    finish(env, sharpe=2.5)
    step(env)
    [ready] = env.registry.list_hypotheses(status="SUBMISSION_READY")
    finish(env, sharpe=0.1, fitness=0.1)
    step(env)
    assert env.registry.get_hypothesis(ready["hypothesis_id"])["status"] == (
        "SUBMISSION_READY"
    )


def test_result_waits_for_its_correlation_check(env):
    env.policy = replace(env.policy, require_correlation_checks=True)
    step(env, slots=1)
    finish(env, sharpe=2.5, checks=[
        {"name": "SELF_CORRELATION", "result": "PENDING"},
    ])
    assert step(env)["results_processed"] == 0


def test_each_result_is_processed_once(env):
    step(env, slots=1)
    finish(env, sharpe=0.1)
    assert step(env, slots=0)["results_processed"] == 1
    assert step(env, slots=0)["results_processed"] == 0


# --- In the loop ------------------------------------------------------------

def enable(env, **options):
    env.config["hypothesis_optimization"] = {"enabled": True, **options}


def job_sources(env):
    return [
        "hypothesis" if "family hypothesis_optimization" in
        get_experiment(env.conn, job["experiment_id"])["notes"] else "template"
        for job in list_jobs(env.conn)
    ]


def test_loop_shares_the_queue_between_hypotheses_and_templates(env):
    enable(env, max_open_candidates=2)
    env.run(EvidenceAdapter(), max_iterations=1)
    sources = job_sources(env)
    assert sources.count("hypothesis") == 2
    assert sources.count("template") >= 1


def test_loop_without_the_setting_uses_templates_only(env):
    assert options_from_config({}).enabled is False
    env.run(EvidenceAdapter(), max_iterations=1)
    assert set(job_sources(env)) == {"template"}


def test_planning_error_does_not_stop_the_loop(env, monkeypatch):
    enable(env)

    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(orchestrator, "run_hypothesis_step", broken)
    env.run(EvidenceAdapter(), max_iterations=1)
    assert set(job_sources(env)) == {"template"}
