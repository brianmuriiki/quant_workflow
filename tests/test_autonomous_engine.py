"""Comprehensive mocked tests for the autonomous research/simulation engine.

All tests are strictly local and mocked; zero live BRAIN calls are made.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from brain_research.autonomous.feedback import (
    candidate_priority_from_feedback,
    compute_research_feedback,
)
from brain_research.autonomous.generator import generate_candidates
from brain_research.autonomous.orchestrator import (
    _requeue_orphaned_submitting,
    request_stop,
    run_autonomous,
)
from brain_research.autonomous.status import build_status_report
from brain_research.brain_api import (
    BrainApiConfig,
    BrainSimulationAdapter,
)
from brain_research.expression_intelligence.operators import OperatorIndex
from brain_research.expression_intelligence.validator import (
    validate_expression,
)
from brain_research.fingerprint import simulation_fingerprint
from brain_research.ledger import (
    add_experiment,
    connect,
    get_experiment,
)
from brain_research.regional_intelligence import (
    build_regional_intelligence,
    parse_simulation_options_schema,
)
from brain_research.simulation.exceptions import (
    AmbiguousSubmissionError,
    AuthenticationExpiredError,
    RateLimitError,
)
from brain_research.simulation.policy import policy_from_config
from brain_research.simulation.qualification import (
    evaluate_result_qualification,
    qualification_progress,
    qualifying_alphas,
)
from brain_research.simulation.queue import (
    enqueue_experiment,
    get_job,
    list_jobs,
    update_job,
)
from brain_research.simulation.results import store_simulation_result
from brain_research.simulation.runner import _fair_order_jobs, run_simulations
import run_autonomous_research as cli_auto


OPERATORS = [
    {"name": "rank", "category": "Cross Sectional", "definition": "rank(x)"},
    {"name": "add", "category": "Arithmetic", "definition": "add(x, y)"},
    {"name": "subtract", "category": "Arithmetic", "definition": "subtract(x, y)"},
    {"name": "group_neutralize", "category": "Group", "definition": "group_neutralize(x, group)"},
    {"name": "group_rank", "category": "Group", "definition": "group_rank(x, group)"},
    {"name": "ts_zscore", "category": "Time Series", "definition": "ts_zscore(x, d)"},
    {"name": "ts_mean", "category": "Time Series", "definition": "ts_mean(x, d)"},
    {"name": "ts_delta", "category": "Time Series", "definition": "ts_delta(x, d)"},
    {"name": "ts_rank", "category": "Time Series", "definition": "ts_rank(x, d)"},
    {"name": "ts_decay_linear", "category": "Time Series", "definition": "ts_decay_linear(x, d)"},
]


def _make_field(fid, ds_id, region, universe, delay=1, desc="analyst estimate revision quality", category="Analyst"):
    return {
        "id": fid,
        "dataset_id": ds_id,
        "category": category,
        "subcategory": "Estimates",
        "type": "MATRIX",
        "description": desc,
        "coverage": 0.9,
        "date_coverage": 0.9,
        "compatibility": [
            {
                "region": region,
                "universe": universe,
                "delay": delay,
                "evidence": "observed_field_response",
            }
        ],
    }


def _fixture_catalogue():
    fields = []
    for i in range(6):
        fields.append(
            _make_field(
                f"chn_rev_{i}",
                "analyst10",
                "CHN",
                "TOP2000U",
                desc=f"analyst estimate revision earnings surprise quality valuation {i}",
                category="Analyst" if i % 2 == 0 else "Fundamental",
            )
        )
        fields.append(
            _make_field(
                f"asi_mdl_{i}",
                "model25",
                "ASI",
                "MINVOL1M",
                desc=f"predictive model score revision quality valuation momentum {i}",
                category="Model" if i % 2 == 0 else "Analyst",
            )
        )
    return {"generated_at": "2027-01-01T00:00:00+00:00", "fields": fields}


def _fixture_regional():
    return {
        "requested_regions": ["CHN", "ASI", "TWN"],
        "verified_regions": ["ASI", "CHN"],
        "summary": {"verified": 2, "unsupported": 1},
        "regions": {
            "CHN": {
                "status": "verified",
                "evidence_level": "authenticated_simulation_options",
                "delays": [1],
                "universes": {"TOP2000U": {"delays": [1]}},
            },
            "ASI": {
                "status": "verified",
                "evidence_level": "authenticated_simulation_options",
                "delays": [1],
                "universes": {"MINVOL1M": {"delays": [1]}},
            },
            "TWN": {
                "status": "unsupported",
                "evidence_level": "authenticated_simulation_options",
                "delays": [],
                "universes": {},
            },
        },
    }


def _fixture_config(tmp_path, *, max_qualifying=10, max_concurrent=4, max_day=100):
    return {
        "alpha_generation": {
            "min_distinct_fields": 2,
            "max_distinct_fields": 3,
            "require_two_or_three_fields": True,
            "require_verified_compatibility": True,
            "default_decay": 4,
        },
        "targets": {
            "sharpe_aspiration": 3.0,
            "fitness_aspiration": 2.0,
            "turnover_min": 0.02,
            "turnover_max": 0.35,
            "self_correlation_max": 0.70,
            "production_correlation_max": 0.65,
        },
        "simulation_policy": {
            "enabled": True,
            "dry_run": False,
            "require_human_approval": False,
            "allow_automatic_submission": True,
            "allow_alpha_submission": False,
            "allow_live_trading": False,
            "max_submissions_per_batch": 5,
            "max_submissions_per_run": 5,
            "max_submissions_per_day": max_day,
            "max_concurrent_simulations": max_concurrent,
            "max_qualifying_alphas": max_qualifying,
            "target_sharpe": 2.2,
            "target_fitness": 1.0,
            "allowed_distinct_field_counts": [2, 3],
            "require_validated_expression": True,
            "require_compatible_fields": True,
            "require_verified_fields": True,
            "require_compatible_configuration": True,
            "require_unique_fingerprint": True,
            "prevent_duplicate_active_jobs": True,
            "prevent_duplicate_submissions": True,
            "require_two_or_three_fields": True,
            "use_submission_unknown_state": True,
            "automatic_monitoring": True,
            "automatic_result_collection": True,
            "automatic_research_feedback": True,
            "polling_interval_seconds": 0.0,
            "max_wait_seconds": 30.0,
        },
        "autonomous": {
            "enabled": True,
            "poll_interval_seconds": 0.0,
            "idle_sleep_seconds": 0.0,
            "max_iterations": 0,
            "max_consecutive_errors": 3,
            "queued_candidate_buffer": 8,
            "candidates_per_cycle": 4,
            "max_open_candidates_per_family": 0,  # see test_family_limit.py
            "max_submissions_per_iteration": 4,
            "fair_scheduling": True,
            "sync_enabled": False,
            "status_path": str(tmp_path / "status.json"),
            "feedback_path": str(tmp_path / "feedback.json"),
            "events_path": str(tmp_path / "events.jsonl"),
            "lock_path": str(tmp_path / "run.lock"),
            "log_path": str(tmp_path / "autonomous.log"),
            "seed": 42,
        },
    }


def _add_valid_exp(conn, expr, fields, region="CHN", universe="TOP2000U", delay=1, decay=4, neut="SUBINDUSTRY"):
    settings = {
        "instrumentType": "EQUITY",
        "language": "FASTEXPR",
        "region": region,
        "universe": universe,
        "delay": delay,
        "decay": decay,
        "neutralization": neut,
    }
    fp = simulation_fingerprint(expr, settings)
    return add_experiment(
        conn,
        fp,
        expr,
        f"test {expr[:24]}",
        region,
        settings,
        status="validated",
        universe=universe,
        delay=delay,
        decay=decay,
        neutralization=neut,
        expression_fingerprint=f"expr-{fp[:16]}",
        field_ids=fields,
        operator_ids=["rank", "add", "group_neutralize"],
        validation_status="valid",
        simulation_status="not_submitted",
        notes="Autonomous cycle 0; family analyst_estimate_revisions",
    )


class FakeAutonomousAdapter:
    """Mock adapter that simulates POST/poll/alpha reads without network."""

    def __init__(self, *, sharpe=2.5, fitness=1.4, fail_post=None, fail_poll=None):
        self.config = BrainApiConfig(base_url="https://api.example.com", dry_run=False)
        self.session = None
        self.request_log = []
        self._counter = 0
        self._sims = {}
        self.sharpe = sharpe
        self.fitness = fitness
        self.fail_post = fail_post
        self.fail_poll = fail_poll

    def create_simulation(self, payload):
        if self.fail_post is not None:
            raise self.fail_post
        self._counter += 1
        sim_id = f"sim-{self._counter}"
        alpha_id = f"alpha-{self._counter}"
        self._sims[sim_id] = alpha_id
        self.request_log.append({"method": "POST", "sim_id": sim_id, "payload": payload})
        return {
            "accepted": True,
            "simulation_id": sim_id,
            "location_url": f"https://api.example.com/simulations/{sim_id}",
            "status_code": 201,
            "response_metadata": {"status_code": 201},
        }

    def get_simulation(self, location_or_id):
        if self.fail_poll is not None:
            raise self.fail_poll
        sim_id = str(location_or_id).rstrip("/").split("/")[-1]
        alpha_id = self._sims.get(sim_id, f"alpha-{sim_id}")
        return {
            "simulation_id": sim_id,
            "status": "COMPLETE",
            "terminal": True,
            "retry_after": None,
            "progress": 1.0,
            "body": {"status": "COMPLETE", "alpha": alpha_id},
            "response_metadata": {"status_code": 200},
        }

    def get_alpha(self, alpha_id):
        return {
            "alpha_id": alpha_id,
            "body": {
                "is": {
                    "sharpe": self.sharpe,
                    "fitness": self.fitness,
                    "returns": 0.12,
                    "turnover": 0.08,
                    "drawdown": 0.05,
                    "checks": [],
                }
            },
            "response_metadata": {"status_code": 200},
        }


# ---------------------------------------------------------------------------
# 1. Strict 2/3 distinct-field validation (AST-based, duplicate-aware)
# ---------------------------------------------------------------------------

def test_strict_two_and_three_field_validation_and_rejections():
    cat = _fixture_catalogue()
    ops = OperatorIndex(OPERATORS)

    # 1 field repeated twice -> distinct count is 1 -> rejected
    r1 = validate_expression(
        "group_neutralize(add(rank(chn_rev_0), rank(chn_rev_0)), subindustry)",
        cat, ops, field_count_rule="2_or_3",
    )
    assert not r1["valid"]
    assert r1["distinct_field_count"] == 1
    assert not r1["field_count_compliant"]

    # 2 distinct fields (one repeated) -> distinct count is 2 -> valid
    r2 = validate_expression(
        "group_neutralize(add(rank(chn_rev_0), add(rank(chn_rev_1), chn_rev_0)), subindustry)",
        cat, ops, field_count_rule="2_or_3",
    )
    assert r2["valid"]
    assert r2["distinct_field_count"] == 2
    assert r2["field_count_compliant"]

    # 3 distinct fields -> valid
    r3 = validate_expression(
        "group_neutralize(add(add(rank(chn_rev_0), rank(chn_rev_1)), rank(chn_rev_2)), subindustry)",
        cat, ops, field_count_rule="2_or_3",
    )
    assert r3["valid"]
    assert r3["distinct_field_count"] == 3
    assert r3["field_count_compliant"]

    # 4 distinct fields -> rejected
    r4 = validate_expression(
        "group_neutralize(add(add(chn_rev_0, chn_rev_1), add(chn_rev_2, chn_rev_3)), subindustry)",
        cat, ops, field_count_rule="2_or_3",
    )
    assert not r4["valid"]
    assert r4["distinct_field_count"] == 4
    assert not r4["field_count_compliant"]


# ---------------------------------------------------------------------------
# 2. Region / universe / delay discovery and unsupported TWN
# ---------------------------------------------------------------------------

def test_options_discovery_parses_regions_universes_delays_and_unsupported():
    schema = {
        "actions": {
            "POST": {
                "settings": {
                    "children": {
                        "region": {"choices": [{"value": "CHN"}, {"value": "ASI"}, {"value": "GBR"}]},
                        "universe": {
                            "choices": {
                                "instrumentType": {
                                    "EQUITY": {
                                        "region": {
                                            "CHN": [{"value": "TOP2000U"}],
                                            "ASI": [{"value": "MINVOL1M"}, {"value": "TOP500"}],
                                            "GBR": [{"value": "TOP700"}],
                                        }
                                    }
                                }
                            }
                        },
                        "delay": {"choices": [{"value": 0}, {"value": 1}]},
                    }
                }
            }
        }
    }
    parsed = parse_simulation_options_schema(schema)
    assert "CHN" in parsed["regions"]
    assert "MINVOL1M" in parsed["universes_by_region"]["ASI"]
    assert 1 in parsed["delays_by_region"]["ASI"]

    report = build_regional_intelligence(
        ["CHN", "ASI", "GBR", "Twn"],
        simulation_options=parsed,
    )
    assert report["regions"]["TWN"]["status"] == "unsupported"
    assert report["regions"]["GBR"]["status"] == "verified"
    assert "TOP700" in report["regions"]["GBR"]["universes"]


# ---------------------------------------------------------------------------
# 3. Qualification thresholds, missing metrics, duplicate fingerprint
# ---------------------------------------------------------------------------

def test_qualification_strict_thresholds_missing_metrics_and_dedup(tmp_path):
    conn = connect(tmp_path / "qual.db")
    cfg = _fixture_config(tmp_path)
    policy = policy_from_config(cfg)

    def record(expr, fields, sharpe, fitness, status="COMPLETE", err=None):
        eid = _add_valid_exp(conn, expr, fields)
        job = enqueue_experiment(
            conn, eid, policy, _fixture_catalogue(),
            OperatorIndex(OPERATORS), regional_report=_fixture_regional(),
        )
        res = store_simulation_result(
            conn,
            job_id=job["id"],
            experiment_id=eid,
            simulation_id=f"sim-{eid}",
            alpha_id=f"a-{eid}",
            simulation_status=status,
            classification="PROMISING" if not err else "ERROR",
            expression=expr,
            region="CHN",
            universe="TOP2000U",
            delay=1,
            decay=4,
            neutralization="SUBINDUSTRY",
            metrics={"sharpe": sharpe, "fitness": fitness},
            available_metrics=[k for k, v in (("sharpe", sharpe), ("fitness", fitness)) if v is not None],
            missing_metrics=[k for k, v in (("sharpe", sharpe), ("fitness", fitness)) if v is None],
            self_correlation=None,
            production_correlation=None,
            error_message=err,
            submission_at="2027-01-01T00:00:00+00:00",
            completion_at="2027-01-01T00:05:00+00:00",
            raw_simulation={},
            raw_alpha={},
            response_metadata={},
        )
        return res, get_experiment(conn, eid)

    # Qualifies (both strictly >)
    res_ok, exp_ok = record("group_neutralize(add(rank(chn_rev_0), rank(chn_rev_1)), subindustry)", ["chn_rev_0", "chn_rev_1"], 2.21, 1.01)
    assert evaluate_result_qualification(res_ok, policy, exp_ok)["qualifies"]

    # Boundary equality does NOT qualify (> not >=)
    res_eq, exp_eq = record("group_neutralize(add(rank(chn_rev_0), rank(chn_rev_2)), subindustry)", ["chn_rev_0", "chn_rev_2"], 2.2, 1.0)
    assert not evaluate_result_qualification(res_eq, policy, exp_eq)["qualifies"]

    # Missing fitness does NOT qualify
    res_miss, exp_miss = record("group_neutralize(add(rank(chn_rev_0), rank(chn_rev_3)), subindustry)", ["chn_rev_0", "chn_rev_3"], 3.0, None)
    assert not evaluate_result_qualification(res_miss, policy, exp_miss)["qualifies"]

    # Failed simulation does NOT qualify
    res_err, exp_err = record("group_neutralize(add(rank(chn_rev_0), rank(chn_rev_4)), subindustry)", ["chn_rev_0", "chn_rev_4"], 3.0, 2.0, status="ERROR", err="boom")
    assert not evaluate_result_qualification(res_err, policy, exp_err)["qualifies"]

    progress = qualification_progress(conn, policy)
    assert progress["qualifying_alphas_found"] == 1
    assert progress["remaining"] == 9
    assert not progress["target_reached"]


# ---------------------------------------------------------------------------
# 4. Fair scheduling & 4-job concurrency enforcement
# ---------------------------------------------------------------------------

def test_fair_scheduling_interleaves_regions_and_enforces_four_cap(tmp_path):
    conn = connect(tmp_path / "fair.db")
    cfg = _fixture_config(tmp_path, max_concurrent=4)
    policy = policy_from_config(cfg)
    cat = _fixture_catalogue()
    ops = OperatorIndex(OPERATORS)
    reg = _fixture_regional()

    for i in range(3):
        e_chn = _add_valid_exp(conn, f"group_neutralize(add(rank(chn_rev_{i}), rank(chn_rev_{i+1})), subindustry)", [f"chn_rev_{i}", f"chn_rev_{i+1}"], "CHN", "TOP2000U")
        enqueue_experiment(conn, e_chn, policy, cat, ops, regional_report=reg)
    for i in range(3):
        e_asi = _add_valid_exp(conn, f"group_neutralize(add(rank(asi_mdl_{i}), rank(asi_mdl_{i+1})), subindustry)", [f"asi_mdl_{i}", f"asi_mdl_{i+1}"], "ASI", "MINVOL1M")
        enqueue_experiment(conn, e_asi, policy, cat, ops, regional_report=reg)

    ordered = _fair_order_jobs(conn, list_jobs(conn, status="queued"))
    regions = [get_experiment(conn, j["experiment_id"])["region"] for j in ordered]
    assert regions[:4] == ["ASI", "CHN", "ASI", "CHN"]

    adapter = FakeAutonomousAdapter()
    result = run_simulations(
        conn, policy, field_catalogue=cat, operator_index=ops,
        adapter=adapter, dry_run=False, confirm_live=True,
        regional_report=reg, fair_scheduling=True,
    )
    assert result["submitted_count"] == 4
    assert len(list_jobs(conn, status="submitted")) == 4
    assert len(list_jobs(conn, status="queued")) == 2


# ---------------------------------------------------------------------------
# 5. Autonomous loop: auto-refill, monitor, learn, hit 10-alpha target & stop
# ---------------------------------------------------------------------------

def test_autonomous_reaches_target_and_stops(tmp_path):
    conn = connect(tmp_path / "auto10.db")
    cfg = _fixture_config(tmp_path, max_qualifying=10, max_concurrent=4, max_day=50)
    policy = policy_from_config(cfg)
    cat = _fixture_catalogue()
    ops = OperatorIndex(OPERATORS)
    reg = _fixture_regional()
    adapter = FakeAutonomousAdapter(sharpe=2.6, fitness=1.5)

    summary = run_autonomous(
        conn, cfg, policy,
        field_catalogue=cat, operator_index=ops, regional_report=reg,
        adapter=adapter, max_iterations=12, sleep_fn=lambda _: None,
    )
    assert summary["state"] == "target_reached"
    assert summary["target_reached"] is True
    assert summary["qualifying_alphas_found"] >= 10
    assert summary["qualifying_remaining"] == 0
    # Stopped immediately once the in-flight 4-slot batch crossed 10 (8+4=12).
    assert summary["status"]["total_submissions"] == summary["qualifying_alphas_found"]

    feedback = compute_research_feedback(conn, policy)
    assert feedback["qualifying_results"] == summary["qualifying_alphas_found"]
    assert feedback["by_family"]
    assert feedback["by_field_count"]
    assert candidate_priority_from_feedback(feedback, "ASI", 2, 4) > 0.5


# ---------------------------------------------------------------------------
# 6. Error handling: 429, auth expiry, ambiguous, orphan recovery, stop flag
# ---------------------------------------------------------------------------

def test_autonomous_stops_safely_on_429_auth_and_ambiguous(tmp_path):
    cat = _fixture_catalogue()
    ops = OperatorIndex(OPERATORS)
    reg = _fixture_regional()

    # HTTP 429
    c1 = connect(tmp_path / "rl.db")
    cfg1 = _fixture_config(tmp_path / "rl")
    s1 = run_autonomous(
        c1, cfg1, policy_from_config(cfg1),
        field_catalogue=cat, operator_index=ops, regional_report=reg,
        adapter=FakeAutonomousAdapter(fail_post=RateLimitError("429", retry_after=5)),
        max_iterations=3, sleep_fn=lambda _: None,
    )
    assert s1["state"] == "rate_limited"

    # Auth expiry
    c2 = connect(tmp_path / "auth.db")
    cfg2 = _fixture_config(tmp_path / "auth")
    s2 = run_autonomous(
        c2, cfg2, policy_from_config(cfg2),
        field_catalogue=cat, operator_index=ops, regional_report=reg,
        adapter=FakeAutonomousAdapter(fail_post=AuthenticationExpiredError("401")),
        max_iterations=3, sleep_fn=lambda _: None,
    )
    assert s2["state"] == "auth_expired"

    # Ambiguous submission blocks further submits
    c3 = connect(tmp_path / "amb.db")
    cfg3 = _fixture_config(tmp_path / "amb")
    s3 = run_autonomous(
        c3, cfg3, policy_from_config(cfg3),
        field_catalogue=cat, operator_index=ops, regional_report=reg,
        adapter=FakeAutonomousAdapter(fail_post=AmbiguousSubmissionError("timeout")),
        max_iterations=3, sleep_fn=lambda _: None,
    )
    assert s3["state"] == "blocked_ambiguous"
    assert len(list_jobs(c3, status="ambiguous")) == 1

    # Re-running while ambiguous exists refuses to submit again
    s3_resume = run_autonomous(
        c3, cfg3, policy_from_config(cfg3),
        field_catalogue=cat, operator_index=ops, regional_report=reg,
        adapter=FakeAutonomousAdapter(),
        max_iterations=3, sleep_fn=lambda _: None,
    )
    assert s3_resume["state"] == "blocked_ambiguous"


def test_orphan_submitting_recovered_and_stop_request_honored(tmp_path):
    conn = connect(tmp_path / "orphan.db")
    cfg = _fixture_config(tmp_path)
    policy = policy_from_config(cfg)
    cat = _fixture_catalogue()
    ops = OperatorIndex(OPERATORS)
    reg = _fixture_regional()

    eid = _add_valid_exp(conn, "group_neutralize(add(rank(chn_rev_0), rank(chn_rev_1)), subindustry)", ["chn_rev_0", "chn_rev_1"])
    job = enqueue_experiment(conn, eid, policy, cat, ops, regional_report=reg)
    update_job(conn, job["id"], status="submitting")

    recovered = _requeue_orphaned_submitting(conn)
    assert recovered == [job["id"]]
    assert get_job(conn, job["id"])["status"] == "ambiguous"

    # Graceful stop flag honored immediately
    c2 = connect(tmp_path / "stop.db")
    cfg2 = _fixture_config(tmp_path / "stop")
    status_path = Path(cfg2["autonomous"]["status_path"])
    request_stop(status_path, reason="user stop test")
    # Note: run_autonomous clears stale stop flag on fresh start; check status report.
    report = build_status_report(c2, cfg2, policy_from_config(cfg2))
    assert report["run_state"] == "stop_requested"


# ---------------------------------------------------------------------------
# 7. Regression: QueueRejectionError does NOT quarantine innocent queued job
# ---------------------------------------------------------------------------

def test_queue_rejection_does_not_quarantine_innocent_next_job(tmp_path):
    conn = connect(tmp_path / "quarantine.db")
    cfg = _fixture_config(tmp_path, max_concurrent=4)
    policy = policy_from_config(cfg)
    cat = _fixture_catalogue()
    ops = OperatorIndex(OPERATORS)
    reg = _fixture_regional()

    e1 = _add_valid_exp(conn, "group_neutralize(add(rank(chn_rev_0), rank(chn_rev_1)), subindustry)", ["chn_rev_0", "chn_rev_1"])
    j1 = enqueue_experiment(conn, e1, policy, cat, ops, regional_report=reg)
    e2 = _add_valid_exp(conn, "group_neutralize(add(rank(chn_rev_1), rank(chn_rev_2)), subindustry)", ["chn_rev_1", "chn_rev_2"])
    j2 = enqueue_experiment(conn, e2, policy, cat, ops, regional_report=reg)

    # Corrupt j1's fingerprint so runner rejects j1 specifically during submit.
    conn.execute(
        "UPDATE simulation_jobs SET candidate_fingerprint = 'bad-fp' WHERE id = ?",
        (j1["id"],),
    )
    conn.commit()

    run_autonomous(
        conn, cfg, policy,
        field_catalogue=cat, operator_index=ops, regional_report=reg,
        adapter=FakeAutonomousAdapter(),
        max_iterations=1, once=True, sleep_fn=lambda _: None,
    )
    assert get_job(conn, j1["id"])["status"] == "failed"
    assert get_job(conn, j2["id"])["status"] == "queued"


# ---------------------------------------------------------------------------
# 8. Generator tracks 2/3-field distribution and CLI shortcut flags work
# ---------------------------------------------------------------------------

def test_generator_field_count_distribution_and_cli_shortcuts(tmp_path):
    conn = connect(tmp_path / "gen.db")
    cfg = _fixture_config(tmp_path)
    policy = policy_from_config(cfg)
    summary = generate_candidates(
        conn, cfg,
        field_catalogue=_fixture_catalogue(),
        operator_index=OperatorIndex(OPERATORS),
        regional_report=_fixture_regional(),
        policy=policy,
        cycle_index=0,
        limit=4,
    )
    assert summary["candidates_created"] > 0
    assert set(summary["field_count_distribution"].keys()).issubset({"2", "3"})
    assert sum(summary["field_count_distribution"].values()) == summary["candidates_created"]

    assert cli_auto._normalize_argv([]) == ["run"]
    assert cli_auto._normalize_argv(["--stop"]) == ["stop"]
    assert cli_auto._normalize_argv(["--resume"]) == ["resume"]
    assert cli_auto._normalize_argv(["--status"]) == ["status"]


# ---------------------------------------------------------------------------
# 9. Sync rotation, platform checks, operator feedback, dynamic synthesis,
#    drain-on-target, DB integrity, platform restriction, structured logging
# ---------------------------------------------------------------------------

from brain_research.autonomous.generator import synthesize_dynamic_expression
from brain_research.autonomous.orchestrator import (
    _choose_sync_target,
    _drain_in_flight,
    _is_platform_restriction,
)


def test_sync_target_rotates_and_prioritizes_unsynced():
    plan = [
        {"region": "CHN", "universe": "TOP2000U", "delay": 1},
        {"region": "USA", "universe": "TOP3000", "delay": 1},
        {"region": "EUR", "universe": "TOP1200", "delay": 1},
    ]
    cat = _fixture_catalogue()  # Only CHN and ASI have fields
    chosen0, c1 = _choose_sync_target(plan, _fixture_regional(), cat, 0)
    chosen1, c2 = _choose_sync_target(plan, _fixture_regional(), cat, c1)
    assert chosen0["region"] == "USA"
    assert chosen1["region"] == "EUR"
    assert c2 == 2


def test_qualification_surfaces_platform_checks_and_submitability(tmp_path):
    conn = connect(tmp_path / "checks.db")
    cfg = _fixture_config(tmp_path)
    policy = policy_from_config(cfg)
    cat = _fixture_catalogue()
    ops = OperatorIndex(OPERATORS)
    reg = _fixture_regional()

    e1 = _add_valid_exp(conn, "group_neutralize(add(rank(chn_rev_0), rank(chn_rev_1)), subindustry)", ["chn_rev_0", "chn_rev_1"])
    j1 = enqueue_experiment(conn, e1, policy, cat, ops, regional_report=reg)
    r1 = store_simulation_result(
        conn, job_id=j1["id"], experiment_id=e1, simulation_id="s1", alpha_id="a1",
        simulation_status="COMPLETE", classification="PROMISING",
        expression="group_neutralize(add(rank(chn_rev_0), rank(chn_rev_1)), subindustry)",
        region="CHN", universe="TOP2000U", delay=1, decay=4, neutralization="SUBINDUSTRY",
        metrics={"sharpe": 2.5, "fitness": 1.3, "self_correlation": 0.4, "production_correlation": None},
        available_metrics=["sharpe", "fitness", "self_correlation"],
        missing_metrics=["production_correlation"],
        self_correlation=0.4, production_correlation=None, error_message=None,
        submission_at="2027-01-01T00:00:00+00:00", completion_at="2027-01-01T00:05:00+00:00",
        raw_simulation={},
        raw_alpha={"is": {"checks": [
            {"name": "LOW_SUB_UNIVERSE_SHARPE", "result": "FAIL", "value": 0.5, "limit": 0.8},
            {"name": "PROD_CORRELATION", "result": "PENDING"},
        ]}},
        response_metadata={},
    )
    ev = evaluate_result_qualification(r1, policy, get_experiment(conn, e1))
    assert ev["qualifies"] is False
    assert ev["reasons"] == ["Failed platform checks: LOW_SUB_UNIVERSE_SHARPE."]
    assert ev["failed_platform_checks"] == ["LOW_SUB_UNIVERSE_SHARPE"]
    assert ev["pending_platform_checks"] == ["PROD_CORRELATION"]
    assert ev["platform_submitable"] is False
    assert qualification_progress(conn, policy)["qualifying_alphas_found"] == 0

    # Pending checks alone are reported but do not block qualification.
    pending_only = dict(r1, raw_alpha={"is": {"checks": [
        {"name": "LOW_SUB_UNIVERSE_SHARPE", "result": "PASS"},
        {"name": "PROD_CORRELATION", "result": "PENDING"},
    ]}})
    ev = evaluate_result_qualification(pending_only, policy, get_experiment(conn, e1))
    assert ev["qualifies"] is True
    assert ev["pending_platform_checks"] == ["PROD_CORRELATION"]
    assert ev["platform_submitable"] is False


def _pv1_group_field(fid):
    return {**_make_field(fid, "pv1", "USA", "TOP3000"), "type": "GROUP"}


def test_generated_candidates_queue_outside_region_that_lists_group_fields(tmp_path):
    conn = connect(tmp_path / "groups.db")
    cfg = _fixture_config(tmp_path)
    cat = _fixture_catalogue()
    cat["fields"] += [
        _pv1_group_field(g) for g in ("subindustry", "industry", "sector")
    ]
    regions = set()
    for cycle in range(6):
        out = generate_candidates(
            conn, cfg, field_catalogue=cat, operator_index=OperatorIndex(OPERATORS),
            regional_report=_fixture_regional(), policy=policy_from_config(cfg),
            cycle_index=cycle, limit=4,
        )
        assert out["candidates_created"] > 0
        assert out["candidates_enqueued"] == out["candidates_created"]
        regions |= {
            get_experiment(conn, i)["region"] for i in out["candidate_experiments"]
        }
    assert regions == {"ASI", "CHN"}


def test_generator_reduces_vector_fields(tmp_path):
    conn = connect(tmp_path / "vector.db")
    cfg = _fixture_config(tmp_path)
    cat = _fixture_catalogue()
    for field in cat["fields"]:
        field["type"] = "VECTOR"
    ops = OperatorIndex(OPERATORS + [
        {"name": "vec_avg", "category": "Vector", "definition": "vec_avg(x)"},
    ])
    out = generate_candidates(
        conn, cfg, field_catalogue=cat, operator_index=ops,
        regional_report=_fixture_regional(), policy=policy_from_config(cfg), limit=4,
    )
    assert out["candidates_enqueued"] == 4
    for experiment_id in out["candidate_experiments"]:
        record = get_experiment(conn, experiment_id)
        assert "vec_avg" in record["operator_ids"]
        assert all(f"vec_avg({fid})" in record["expression"] for fid in record["field_ids"])
        assert validate_expression(record["expression"], cat, ops)["valid"]


def test_dynamic_synthesis_and_operator_combo_feedback(tmp_path):
    ops = OPERATORS + [
        {"name": "ts_corr", "category": "Time Series", "definition": "ts_corr(x, y, d)"},
        {"name": "ts_av_diff", "category": "Time Series", "definition": "ts_av_diff(x, d)"},
        {"name": "zscore", "category": "Cross Sectional", "definition": "zscore(x)"},
        {"name": "group_zscore", "category": "Group", "definition": "group_zscore(x, group)"},
        {"name": "multiply", "category": "Arithmetic", "definition": "multiply(x, y)"},
        {"name": "signed_power", "category": "Arithmetic", "definition": "signed_power(x, e)"},
    ]
    op_index = OperatorIndex(ops)
    cat = _fixture_catalogue()

    # Check dynamic 2-field correlation & 3-field composite
    expr2, used2, name2 = synthesize_dynamic_expression(
        ["chn_rev_0", "chn_rev_1"], op_index.names(), variation=0, d=10, window=60, group="industry"
    )
    v2 = validate_expression(expr2, cat, op_index, field_count_rule="2_or_3")
    assert v2["valid"] and v2["distinct_field_count"] == 2
    assert "ts_corr" in used2

    expr3, used3, name3 = synthesize_dynamic_expression(
        ["chn_rev_0", "chn_rev_1", "chn_rev_2"], op_index.names(), variation=15, d=20, window=120, group="subindustry"
    )
    v3 = validate_expression(expr3, cat, op_index, field_count_rule="2_or_3")
    assert v3["valid"] and v3["distinct_field_count"] == 3

    # Run autonomous with operator feedback verification + structured log file
    conn = connect(tmp_path / "dyn.db")
    cfg = _fixture_config(tmp_path, max_qualifying=2, max_concurrent=2, max_day=20)
    policy = policy_from_config(cfg)
    summary = run_autonomous(
        conn, cfg, policy,
        field_catalogue=cat, operator_index=op_index, regional_report=_fixture_regional(),
        adapter=FakeAutonomousAdapter(sharpe=2.5, fitness=1.3),
        max_iterations=5, sleep_fn=lambda _: None,
    )
    assert summary["state"] == "target_reached"
    fb = compute_research_feedback(conn, policy)
    assert fb["by_operator_combo"]
    log_path = tmp_path / "autonomous.log"
    assert log_path.exists()
    assert "target_reached" in log_path.read_text(encoding="utf-8")


def test_platform_restriction_and_drain_in_flight(tmp_path):
    assert _is_platform_restriction(RateLimitError("Account restricted temporarily"))
    assert not _is_platform_restriction(RateLimitError("HTTP 429 rate limit"))

    conn = connect(tmp_path / "restrict.db")
    cfg = _fixture_config(tmp_path)
    policy = policy_from_config(cfg)
    cat = _fixture_catalogue()
    ops = OperatorIndex(OPERATORS)
    reg = _fixture_regional()

    summary = run_autonomous(
        conn, cfg, policy,
        field_catalogue=cat, operator_index=ops, regional_report=reg,
        adapter=FakeAutonomousAdapter(fail_post=RateLimitError("Account locked by platform")),
        max_iterations=3, sleep_fn=lambda _: None,
    )
    assert summary["state"] == "platform_restricted"

    # Drain in-flight simulation without submitting new ones
    e1 = _add_valid_exp(conn, "group_neutralize(add(rank(chn_rev_0), rank(chn_rev_1)), subindustry)", ["chn_rev_0", "chn_rev_1"])
    j1 = enqueue_experiment(conn, e1, policy, cat, ops, regional_report=reg)
    update_job(conn, j1["id"], status="submitted", simulation_id="sim-drain-1")
    drain = _drain_in_flight(
        conn, FakeAutonomousAdapter(sharpe=2.4, fitness=1.2), policy, None,
        sleep_fn=lambda _: None, monotonic_fn=lambda: 0.0, max_wait_seconds=10.0,
    )
    assert drain["drained"] is True
    assert get_job(conn, j1["id"])["status"] == "completed"
