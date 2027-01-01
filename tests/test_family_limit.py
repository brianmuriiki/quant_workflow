"""The generator spreads open candidates across idea families (offline)."""

from collections import Counter

import pytest
from test_autonomous_engine import _make_field
from test_loop_reliability import Env

from brain_research.autonomous.feedback import experiment_family
from brain_research.autonomous.generator import generate_candidates
from brain_research.ledger import get_experiment
from brain_research.simulation.queue import list_jobs, update_job


@pytest.fixture
def env(tmp_path):
    env = Env(tmp_path)
    env.config["autonomous"]["max_open_candidates_per_family"] = 2
    # Fields that fit several families, so the limit has alternatives.
    env.catalogue["fields"] = [
        _make_field(
            f"chn_{i}", "ds", "CHN", "TOP2000U",
            desc="analyst estimate revision earnings surprise quality "
                 "valuation model score sentiment",
            category=["Analyst", "Fundamental", "Model"][i % 3],
        )
        for i in range(12)
    ]
    return env


def generate(env, limit, cycle=0, family_limit=None):
    if family_limit is not None:
        env.config["autonomous"]["max_open_candidates_per_family"] = family_limit
    return generate_candidates(
        env.conn, env.config, field_catalogue=env.catalogue,
        operator_index=env.operators, regional_report=env.regional,
        policy=env.policy, cycle_index=cycle, limit=limit,
    )


def open_families(env):
    return Counter(
        experiment_family(get_experiment(env.conn, job["experiment_id"]))
        for job in list_jobs(env.conn)
        if job["status"] not in ("completed", "failed")
    )


def test_one_call_is_spread_across_families(env):
    result = generate(env, limit=6)
    assert result["candidates_enqueued"] == 6
    assert max(result["family_counts"].values()) == 2
    assert len(result["family_counts"]) >= 3


def test_refilling_one_at_a_time_stays_spread(env):
    """The steady state of the loop: one slot frees up, one is generated."""
    for cycle in range(6):
        generate(env, limit=1, cycle=cycle)
    families = open_families(env)
    assert sum(families.values()) == 6
    assert max(families.values()) == 2


def test_running_jobs_count_and_finished_jobs_do_not(env):
    generate(env, limit=2, family_limit=2)
    jobs = list_jobs(env.conn)
    [family] = open_families(env)
    update_job(env.conn, jobs[0]["id"], status="running")
    assert family not in generate(env, limit=1, cycle=1)["family_counts"]
    update_job(env.conn, jobs[0]["id"], status="completed")
    assert family in generate(env, limit=1, cycle=2)["family_counts"]


def test_zero_disables_the_limit(env):
    result = generate(env, limit=4, family_limit=0)
    assert max(result["family_counts"].values()) > 2
    assert "family_limit_reached" not in result["skipped"]
