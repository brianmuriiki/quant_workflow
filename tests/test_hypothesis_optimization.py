"""Mocked tests for hypothesis-driven optimization, error repair, cross-region,
RAA, submission readiness, and mandatory 2/3-field + <=8-operator AST limits.

Zero live BRAIN API calls are made.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from brain_research.config import load_config
from brain_research.expression_intelligence.operators import OperatorIndex
from brain_research.expression_intelligence.validator import (
    canonical_ast_fingerprint,
    validate_expression,
)
from brain_research.hypothesis_optimization.cross_region import (
    build_cross_region_candidates,
    classify_generalization,
)
from brain_research.hypothesis_optimization.experiment_selector import (
    select_next_experiments,
)
from brain_research.hypothesis_optimization.expression_generator import (
    generate_initial_expressions,
)
from brain_research.hypothesis_optimization.failure_diagnosis import (
    CATEGORY_CONFIG,
    CATEGORY_DATA,
    CATEGORY_ELIGIBILITY,
    CATEGORY_EXPRESSION_SYNTAX,
    CATEGORY_PERFORMANCE,
    diagnose_simulation_result,
    diagnose_validation_errors,
)
from brain_research.hypothesis_optimization.hypothesis_generator import (
    classify_field_utilization,
    generate_hypotheses,
)
from brain_research.hypothesis_optimization.hypothesis_manager import HypothesisManager
from brain_research.hypothesis_optimization.hypothesis_registry import HypothesisRegistry
from brain_research.hypothesis_optimization.optimization_engine import OptimizationEngine
from brain_research.hypothesis_optimization.region_agnostic import check_raa_eligibility
from brain_research.hypothesis_optimization.repair_engine import (
    compare_parent_and_repair,
    propose_repairs,
)
from brain_research.hypothesis_optimization.submission_readiness import (
    evaluate_submission_readiness,
)
from brain_research.hypothesis_optimization.variation_engine import (
    build_experiment_matrix,
    compute_novelty_score,
    generate_variations,
    structural_similarity,
)
from brain_research.ledger import connect
from brain_research.simulation.policy import policy_from_config
from brain_research.simulation.queue import enqueue_experiment, validate_candidate_for_simulation
from brain_research.fingerprint import simulation_fingerprint
from brain_research.ledger import add_experiment
from hypothesis_report import generate_all_reports

OPERATORS = [
    {"name": "rank", "category": "Cross Sectional", "definition": "rank(x)"},
    {"name": "zscore", "category": "Cross Sectional", "definition": "zscore(x)"},
    {"name": "winsorize", "category": "Cross Sectional", "definition": "winsorize(x, std=4)"},
    {"name": "quantile", "category": "Cross Sectional", "definition": "quantile(x, driver=gaussian)"},
    {"name": "add", "category": "Arithmetic", "definition": "add(x, y)"},
    {"name": "subtract", "category": "Arithmetic", "definition": "subtract(x, y)"},
    {"name": "multiply", "category": "Arithmetic", "definition": "multiply(x, y)"},
    {"name": "divide", "category": "Arithmetic", "definition": "divide(x, y)"},
    {"name": "abs", "category": "Arithmetic", "definition": "abs(x)"},
    {"name": "signed_power", "category": "Arithmetic", "definition": "signed_power(x, e)"},
    {"name": "log", "category": "Arithmetic", "definition": "log(x)"},
    {"name": "ts_zscore", "category": "Time Series", "definition": "ts_zscore(x, d)"},
    {"name": "ts_rank", "category": "Time Series", "definition": "ts_rank(x, d)"},
    {"name": "ts_mean", "category": "Time Series", "definition": "ts_mean(x, d)"},
    {"name": "ts_delta", "category": "Time Series", "definition": "ts_delta(x, d)"},
    {"name": "ts_av_diff", "category": "Time Series", "definition": "ts_av_diff(x, d)"},
    {"name": "ts_decay_linear", "category": "Time Series", "definition": "ts_decay_linear(x, d)"},
    {"name": "ts_corr", "category": "Time Series", "definition": "ts_corr(x, y, d)"},
    {"name": "ts_ir", "category": "Time Series", "definition": "ts_ir(x, d)"},
    {"name": "ts_regression", "category": "Time Series", "definition": "ts_regression(y, x, d, rettype=0)"},
    {"name": "ts_backfill", "category": "Time Series", "definition": "ts_backfill(x, d)"},
    {"name": "group_neutralize", "category": "Group", "definition": "group_neutralize(x, group)"},
    {"name": "group_rank", "category": "Group", "definition": "group_rank(x, group)"},
    {"name": "group_scale", "category": "Group", "definition": "group_scale(x, group)"},
    {"name": "vector_neut", "category": "Group", "definition": "vector_neut(x, y)"},
    {"name": "trade_when", "category": "Transformational", "definition": "trade_when(x, y, z)"},
    {"name": "vec_avg", "category": "Vector", "definition": "vec_avg(x)"},
]


def _field(fid, ds, *, alpha_count=10, user_count=5, underutilized=None, compat=None, category="Model"):
    return {
        "id": fid,
        "dataset_id": ds,
        "category": category,
        "type": "MATRIX",
        "alpha_count": alpha_count,
        "user_count": user_count,
        "underutilized": underutilized,
        "compatibility": compat if compat is not None else [
            {"region": "USA", "universe": "TOP3000", "delay": 1, "evidence": "observed_field_response"},
            {"region": "ASI", "universe": "MINVOL1M", "delay": 1, "evidence": "observed_field_response"},
            {"region": "EUR", "universe": "TOP1200", "delay": 1, "evidence": "observed_field_response"},
        ],
    }


def _cat(include_all=False):
    all_obs = [{"region": "ALL", "universe": "LARGE", "delay": 1, "evidence": "observed_field_response"}] if include_all else []
    return {
        "fields": [
            _field("u1", "ds_u", alpha_count=5, user_count=3, category="Model", compat=[
                {"region": "USA", "universe": "TOP3000", "delay": 1, "evidence": "observed_field_response"},
                {"region": "ASI", "universe": "MINVOL1M", "delay": 1, "evidence": "observed_field_response"},
                {"region": "EUR", "universe": "TOP1200", "delay": 1, "evidence": "observed_field_response"},
            ] + all_obs),
            _field("u2", "ds_u", alpha_count=8, user_count=4, category="Analyst", compat=[
                {"region": "USA", "universe": "TOP3000", "delay": 1, "evidence": "observed_field_response"},
                {"region": "ASI", "universe": "MINVOL1M", "delay": 1, "evidence": "observed_field_response"},
                {"region": "EUR", "universe": "TOP1200", "delay": 1, "evidence": "observed_field_response"},
            ] + all_obs),
            _field("u3", "ds_u", alpha_count=12, user_count=6, category="Fundamental", compat=[
                {"region": "USA", "universe": "TOP3000", "delay": 1, "evidence": "observed_field_response"},
                {"region": "ASI", "universe": "MINVOL1M", "delay": 1, "evidence": "observed_field_response"},
            ] + all_obs),
            _field("e1", "ds_e", alpha_count=500, user_count=100, category="Option", compat=[
                {"region": "USA", "universe": "TOP3000", "delay": 1, "evidence": "observed_field_response"},
                {"region": "ASI", "universe": "MINVOL1M", "delay": 1, "evidence": "observed_field_response"},
                {"region": "EUR", "universe": "TOP1200", "delay": 1, "evidence": "observed_field_response"},
            ] + all_obs),
            _field("e2", "ds_e", alpha_count=900, user_count=150, category="Price Volume", compat=[
                {"region": "USA", "universe": "TOP3000", "delay": 1, "evidence": "observed_field_response"},
            ]),
        ]
    }


def _regional():
    return {
        "requested_regions": ["USA", "ASI", "EUR", "GBR", "ALL"],
        "verified_regions": ["ALL", "ASI", "EUR", "USA"],
        "regions": {
            "USA": {"status": "verified", "universes": {"TOP3000": {"delays": [1]}}, "delays": [1], "neutralizations": ["SUBINDUSTRY", "INDUSTRY", "SECTOR", "MARKET"]},
            "ASI": {"status": "verified", "universes": {"MINVOL1M": {"delays": [1]}}, "delays": [1], "neutralizations": ["COUNTRY", "SUBINDUSTRY", "INDUSTRY"]},
            "EUR": {"status": "verified", "universes": {"TOP1200": {"delays": [1]}}, "delays": [1], "neutralizations": ["SUBINDUSTRY", "INDUSTRY"]},
            "GBR": {"status": "verified", "universes": {"TOP700": {"delays": [1]}}, "delays": [1]},
            "ALL": {"status": "verified", "universes": {"LARGE": {"delays": [1]}}, "delays": [1]},
        },
    }


def _policy():
    cfg = load_config()
    return policy_from_config(cfg)


# ---------------------------------------------------------------------------
# 1. Mandatory complexity limits: 2/3 fields & max 8 BRAIN operators
# ---------------------------------------------------------------------------

def test_mandatory_field_count_and_eight_operator_limits():
    cat = _cat()
    ops = OperatorIndex(OPERATORS)

    # 2 fields, 8 BRAIN function operators -> PASS
    # Calls: group_neutralize, ts_decay_linear, winsorize, rank, ts_zscore, rank, ts_mean, abs (8 total)
    expr_2f_8op = "group_neutralize(ts_decay_linear(winsorize(rank(ts_zscore(u1, 60)), std=3) + rank(ts_mean(abs(u2), 10)), 5), subindustry)"
    r_2_8 = validate_expression(expr_2f_8op, cat, ops, field_count_rule="2_or_3", max_operators=8)
    assert r_2_8["valid"] is True
    assert r_2_8["distinct_field_count"] == 2
    assert r_2_8["operator_count"] == 8
    assert r_2_8["operator_limit_compliant"] is True
    assert r_2_8["symbol_operator_count"] == 1  # '+' is NOT counted as a BRAIN operator call

    # 3 fields, 8 BRAIN function operators -> PASS
    # Calls: group_neutralize, ts_decay_linear, rank, ts_zscore, rank, ts_mean, rank, abs (8 total)
    expr_3f_8op = "group_neutralize(ts_decay_linear(rank(ts_zscore(u1, 60)) + rank(ts_mean(u2, 10)) - rank(abs(u3)), 5), subindustry)"
    r_3_8 = validate_expression(expr_3f_8op, cat, ops, field_count_rule="2_or_3", max_operators=8)
    assert r_3_8["valid"] is True
    assert r_3_8["distinct_field_count"] == 3
    assert r_3_8["operator_count"] == 8
    assert r_3_8["symbol_operator_count"] == 2  # '+' and '-' NOT counted against 8

    # 1 field repeated twice -> distinct count is 1 -> REJECT
    r_1 = validate_expression("rank(u1) + rank(u1)", cat, ops, field_count_rule="2_or_3", max_operators=8)
    assert r_1["valid"] is False
    assert r_1["distinct_field_count"] == 1
    assert r_1["field_count_compliant"] is False

    # 4 distinct fields -> REJECT
    r_4 = validate_expression("rank(u1) + rank(u2) + rank(u3) + rank(e1)", cat, ops, field_count_rule="2_or_3", max_operators=8)
    assert r_4["valid"] is False
    assert r_4["distinct_field_count"] == 4
    assert r_4["field_count_compliant"] is False

    # 9 BRAIN function operators -> REJECT
    # Calls: group_neutralize, ts_decay_linear, winsorize, rank, ts_zscore, winsorize, rank, ts_mean, abs (9 total)
    expr_9op = "group_neutralize(ts_decay_linear(winsorize(rank(ts_zscore(u1, 60)), std=3) + winsorize(rank(ts_mean(abs(u2), 10)), std=3), 5), subindustry)"
    r_9 = validate_expression(expr_9op, cat, ops, field_count_rule="2_or_3", max_operators=8)
    assert r_9["valid"] is False
    assert r_9["operator_count"] == 9
    assert r_9["operator_limit_compliant"] is False
    assert any(e["code"] == "operator_limit_exceeded" for e in r_9["errors"])

    # Arithmetic symbols alone do NOT push count past 8
    expr_arith = "rank(u1) + rank(u2) - u1 + u2 * u1 / (u2 + 1) + u1 - u2"
    r_arith = validate_expression(expr_arith, cat, ops, field_count_rule="2_or_3", max_operators=8)
    assert r_arith["valid"] is True
    assert r_arith["operator_count"] == 2
    assert r_arith["symbol_operator_count"] == 8


def test_invalid_nine_op_expression_blocked_from_queue_cross_region_and_raa(tmp_path):
    cat = _cat(include_all=True)
    ops = OperatorIndex(OPERATORS)
    reg = _regional()
    policy = _policy()
    conn = connect(tmp_path / "block.db")

    nine_op = "group_neutralize(ts_decay_linear(winsorize(rank(ts_zscore(u1, 60)), std=3) + winsorize(rank(ts_mean(abs(u2), 10)), std=3), 5), subindustry)"
    settings = {"instrumentType": "EQUITY", "language": "FASTEXPR", "region": "USA", "universe": "TOP3000", "delay": 1, "decay": 5, "neutralization": "SUBINDUSTRY"}
    eid = add_experiment(
        conn, simulation_fingerprint(nine_op, settings), nine_op, "bad 9op", "USA", settings,
        status="validated", universe="TOP3000", delay=1, decay=5, neutralization="SUBINDUSTRY",
        field_ids=["u1", "u2"], validation_status="valid",
    )
    report = validate_candidate_for_simulation(
        {"id": eid, "expression": nine_op, "settings": settings, "status": "validated", "validation_status": "valid", "simulation_status": "not_submitted", "field_ids": ["u1", "u2"]},
        policy, cat, ops, regional_report=reg,
    )
    assert report["valid"] is False
    assert any(e["code"] == "operator_limit_exceeded" for e in report["errors"])

    hyp = {"hypothesis_id": "H-BAD", "region": "USA", "universe": "TOP3000", "delay": 1, "required_fields": ["u1", "u2"], "settings": settings}
    assert build_cross_region_candidates(hyp, nine_op, cat, ops, reg, max_operators=8)["valid"] is False
    assert check_raa_eligibility(hyp, nine_op, cat, ops, reg, max_operators=8)["eligible"] is False


# ---------------------------------------------------------------------------
# 2. Underutilised classification, diversity, canonical AST & dedup
# ---------------------------------------------------------------------------

def test_underutilised_hypotheses_and_expression_diversity():
    cat = _cat()
    ops = OperatorIndex(OPERATORS)
    assert classify_field_utilization(cat["fields"][0]) == "UNDERUTILISED"
    assert classify_field_utilization(cat["fields"][3]) == "ESTABLISHED"

    hyps = generate_hypotheses(cat, "USA", "TOP3000", 1, limit=6)
    assert hyps
    assert any(h["underutilised_fields"] for h in hyps)
    assert all(h["field_count"] in (2, 3) for h in hyps)

    # Commutative canonical AST equivalence
    assert canonical_ast_fingerprint("add(rank(u1), rank(u2))") == canonical_ast_fingerprint("add(rank(u2), rank(u1))")
    assert structural_similarity("rank(ts_zscore(u1, 60))", "rank(ts_zscore(u2, 20))") == 1.0

    # Novelty prevents exact-config duplicate
    existing = [{
        "expression": "rank(u1) + rank(u2)",
        "expression_fingerprint": validate_expression("rank(u1) + rank(u2)", cat, ops)["fingerprint"],
        "canonical_ast_fingerprint": canonical_ast_fingerprint("rank(u1) + rank(u2)"),
        "structural_signature": "rank",
        "region": "USA", "universe": "TOP3000", "delay": 1, "decay": 5, "neutralization": "SUBINDUSTRY", "truncation": 0.05,
    }]
    score_dup, meta_dup = compute_novelty_score("rank(u1) + rank(u2)", existing[0], existing)
    assert score_dup == 0.0 and meta_dup["exact_config_match"] is True

    # Multiple distinct initial expressions, all valid & <= 8 ops
    initials = generate_initial_expressions(hyps[0], cat, ops, max_operators=8, max_candidates=6)
    assert len(initials) >= 3
    assert all(c["valid"] and c["operator_count"] <= 8 and c["distinct_field_count"] in (2, 3) for c in initials)


# ---------------------------------------------------------------------------
# 3. Failure diagnosis, targeted repair & parent-vs-repair comparison
# ---------------------------------------------------------------------------

def test_failure_diagnosis_and_targeted_repair_stay_within_limits():
    cat = _cat()
    ops = OperatorIndex(OPERATORS)

    v_diags = diagnose_validation_errors([
        {"code": "operator_limit_exceeded", "message": "9 > 8"},
        {"code": "unknown_field", "message": "missing"},
        {"code": "unverified_configuration", "message": "bad cfg"},
    ])
    assert {d["category"] for d in v_diags} == {CATEGORY_EXPRESSION_SYNTAX, CATEGORY_DATA, CATEGORY_CONFIG}

    res = {
        "simulation_status": "COMPLETE",
        "metrics": {"sharpe": 2.35, "fitness": 0.85, "turnover": 0.45, "returns": 0.08},
        "raw_alpha": {"is": {"checks": [
            {"name": "CONCENTRATED_WEIGHT", "result": "FAIL", "value": 0.14, "limit": 0.10},
            {"name": "SELF_CORRELATION", "result": "FAIL", "value": 0.82, "limit": 0.70},
        ]}},
    }
    diags = diagnose_simulation_result(res, target_sharpe=2.2, target_fitness=1.0)
    assert any(d["category"] == CATEGORY_PERFORMANCE and d["subcategory"] == "high_turnover" for d in diags)
    assert any(d["category"] == CATEGORY_ELIGIBILITY and d["subcategory"] == "concentrated_weight" for d in diags)

    repairs = propose_repairs(
        "rank(ts_zscore(u1, 20)) + rank(ts_zscore(u2, 20))",
        {"region": "USA", "universe": "TOP3000", "delay": 1, "decay": 4, "neutralization": "SUBINDUSTRY", "truncation": 0.08},
        diags, cat, ops, required_fields=["u1", "u2"], max_operators=8,
    )
    assert repairs
    assert all(r["valid"] and r["operator_count"] <= 8 and r["distinct_field_count"] in (2, 3) for r in repairs)
    assert compare_parent_and_repair({"sharpe": 2.35, "fitness": 0.85}, {"sharpe": 2.4, "fitness": 1.3}) is True
    assert compare_parent_and_repair({"sharpe": 2.35, "fitness": 0.85}, {"sharpe": 1.8, "fitness": 0.7}) is False


# ---------------------------------------------------------------------------
# 4. Cross-region, RAA, submission readiness, selector, lifecycle & reports
# ---------------------------------------------------------------------------

def test_cross_region_raa_readiness_and_full_lifecycle(tmp_path):
    cat_no_all = _cat(include_all=False)
    cat_all = _cat(include_all=True)
    ops = OperatorIndex(OPERATORS)
    reg = _regional()
    cfg = load_config()
    policy = policy_from_config(cfg)
    conn = connect(tmp_path / "opt.db")

    engine = OptimizationEngine(conn, policy, cat_all, ops, reg, max_operators=8)
    seeded = engine.seed_hypotheses("USA", "TOP3000", 1, limit=2)
    assert seeded
    h = seeded[0]
    expanded = engine.expand_hypothesis(h["hypothesis_id"], max_variants=4)
    assert expanded["candidates"]

    # Schedule via global fair selector
    scheduled = engine.schedule_slots(
        [{"hypothesis_id": h["hypothesis_id"], **c, "operator_count": 3, "distinct_field_count": h["field_count"], "max_operators": 8} for c in expanded["candidates"]],
        available_slots=2,
    )
    assert len(scheduled) == 2
    rec_id = scheduled[0]["record"]["id"]

    # Cross-region & RAA honesty checks
    xr = build_cross_region_candidates(h, expanded["candidates"][0]["expression"], cat_all, ops, reg)
    assert xr["valid"] is True
    assert "GBR" in xr["unavailable_regions"]
    assert classify_generalization([{"region": "USA", "status": "PASSED"}, {"region": "ASI", "status": "PASSED"}, {"region": "EUR", "status": "PASSED"}]) == "broadly_generalizable"
    assert classify_generalization([{"region": "USA", "status": "PASSED"}, {"region": "ASI", "status": "PASSED"}]) == "multi_region"
    assert classify_generalization([{"region": "USA", "status": "PASSED"}]) == "region_specific"

    # Without explicit ALL compatibility, RAA MUST honestly report ineligible
    raa_no = check_raa_eligibility(h, expanded["candidates"][0]["expression"], cat_no_all, ops, reg)
    assert raa_no["eligible"] is False
    # With explicit ALL compatibility, RAA reports eligible
    raa_yes = check_raa_eligibility(h, expanded["candidates"][0]["expression"], cat_all, ops, reg)
    assert raa_yes["eligible"] is True

    # Process a PERFORMANCE_QUALIFIED result (missing correlations -> NOT SUBMISSION_ELIGIBLE)
    perf_res = {
        "simulation_id": "sim-p1", "alpha_id": "a-p1", "simulation_status": "COMPLETE",
        "metrics": {"sharpe": 2.6, "fitness": 1.4, "turnover": 0.12, "returns": 0.10, "self_correlation": None, "production_correlation": None},
        "raw_alpha": {"is": {"checks": [{"name": "LOW_SHARPE", "result": "PASS"}, {"name": "PROD_CORRELATION", "result": "PENDING"}]}},
    }
    out_perf = engine.process_completed_result(h["hypothesis_id"], rec_id, perf_res)
    assert out_perf["readiness"]["state"] == "PERFORMANCE_QUALIFIED"
    assert out_perf["readiness"]["submission_eligible"] is False

    # Process a fully eligible result (all checks PASS, correlations present)
    full_res = {
        "simulation_id": "sim-ok", "alpha_id": "a-ok", "simulation_status": "COMPLETE",
        "metrics": {"sharpe": 2.8, "fitness": 1.6, "turnover": 0.12, "returns": 0.11, "self_correlation": 0.35, "production_correlation": 0.40},
        "raw_alpha": {"is": {"checks": [{"name": "LOW_SHARPE", "result": "PASS"}, {"name": "LOW_FITNESS", "result": "PASS"}]}},
    }
    out_ok = engine.process_completed_result(h["hypothesis_id"], rec_id, full_res)
    assert out_ok["readiness"]["state"] == "SUBMISSION_ELIGIBLE"
    assert out_ok["hypothesis"]["status"] == "SUBMISSION_READY"

    # Global priority selector orders repair > cross_region > raa > variation > initial
    pool = [
        {"hypothesis_id": "H1", "stage": "initial", "distinct_field_count": 2, "operator_count": 3, "novelty_score": 0.9},
        {"hypothesis_id": "H2", "stage": "repair", "distinct_field_count": 2, "operator_count": 4, "novelty_score": 0.5},
        {"hypothesis_id": "H3", "stage": "cross_region", "distinct_field_count": 3, "operator_count": 5, "novelty_score": 0.7},
        {"hypothesis_id": "H4", "stage": "raa", "distinct_field_count": 2, "operator_count": 3, "novelty_score": 0.6},
        {"hypothesis_id": "H5", "stage": "initial", "distinct_field_count": 2, "operator_count": 9, "novelty_score": 1.0},  # MUST be dropped!
    ]
    picked = select_next_experiments(pool, available_slots=4)
    assert [p["stage"] for p in picked] == ["repair", "cross_region", "raa", "initial"]
    assert all(p["operator_count"] <= 8 for p in picked)

    # All 7 reports + dashboard generated cleanly
    rep_dir = tmp_path / "reports"
    summary = generate_all_reports(conn, cfg, output_dir=rep_dir)
    assert summary["reports_written"] == 7
    assert summary["dashboard"]["qualifying_alphas_found"] == 1
    assert summary["dashboard"]["target_qualifying_alphas"] == 10
    for name in (
        "hypothesis_optimization_report.md",
        "expression_diversity_report.md",
        "error_diagnosis_report.md",
        "automatic_repair_report.md",
        "cross_region_comparison_report.md",
        "region_agnostic_report.md",
        "submission_readiness_report.md",
    ):
        assert (rep_dir / name).exists()
