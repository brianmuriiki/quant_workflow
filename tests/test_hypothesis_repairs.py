"""Repair tests: lookback rewriting, recorded settings, no-op repairs."""

import sqlite3

import pytest
from test_hypothesis_optimization import OPERATORS, _cat, _policy, _regional

from hypothesis_report import generate_all_reports
from brain_research.config import load_config
from brain_research.expression_intelligence.operators import OperatorIndex
from brain_research.hypothesis_optimization.hypothesis_registry import (
    HypothesisRegistry,
)
from brain_research.hypothesis_optimization.optimization_engine import (
    OptimizationEngine,
)
from brain_research.hypothesis_optimization.repair_engine import (
    _bump_lookbacks,
    _shrink_lookbacks,
    propose_repairs,
)
from brain_research.ledger import connect

# Definitions as written in BRAIN's catalogue.
CATALOGUE_STYLE = [
    {"name": "ts_backfill", "definition": "ts_backfill(x,lookback = d, k=1)"},
    {"name": "ts_regression",
     "definition": "ts_regression(y, x, d, lag = 0, rettype = 0)"},
    {"name": "kth_element", "definition": "kth_element(x, d, k, ignore=“NaN”)"},
    {"name": "group_backfill",
     "definition": "group_backfill(x, group, d, std = 4.0)"},
]
OPS = OperatorIndex(
    [o for o in OPERATORS
     if o["name"] not in {c["name"] for c in CATALOGUE_STYLE}]
    + CATALOGUE_STYLE
)
SETTINGS = {
    "region": "USA", "universe": "TOP3000", "delay": 1, "decay": 4,
    "neutralization": "SUBINDUSTRY", "truncation": 0.08,
}
EXPRESSION = "signed_power(rank(ts_zscore(u1, 20)) + rank(ts_zscore(u2, 20)), 2)"


def propose(subcategory, expression=EXPRESSION, **settings):
    return propose_repairs(
        expression, {**SETTINGS, **settings},
        [{"category": "performance", "subcategory": subcategory,
          "repairable": True}],
        _cat(), OPS, required_fields=["u1", "u2"],
    )


def by_strategy(repairs):
    return {r["repair_strategy"]: r for r in repairs}


@pytest.mark.parametrize("expression, longer", [
    ("ts_mean(u1, 20)", "ts_mean(u1, 40)"),
    ("ts_corr(u1, u2, 60)", "ts_corr(u1, u2, 120)"),
    ("ts_mean(ts_delta(u1, 5), 200)", "ts_mean(ts_delta(u1, 10), 250)"),
    ("ts_mean(u1, d=20)", "ts_mean(u1, d=40)"),
    # Windows that are not the last argument.
    ("ts_regression(u1, u2, 60, rettype=2)",
     "ts_regression(u1, u2, 120, rettype=2)"),
    ("kth_element(u1, 20, 2)", "kth_element(u1, 40, 2)"),
    ("group_backfill(u1, industry, 20, std=4)",
     "group_backfill(u1, industry, 40, std=4)"),
    ("ts_backfill(u1, 60, 3)", "ts_backfill(u1, 120, 3)"),
    ("ts_backfill(u1, lookback=60, k=3)", "ts_backfill(u1, lookback=120, k=3)"),
    # Numbers that are not windows.
    ("signed_power(u1, 2)", "signed_power(u1, 2)"),
    ("winsorize(u1, 4)", "winsorize(u1, 4)"),
    ("add(u1, 20)", "add(u1, 20)"),
    ("unknown_op(u1, 20)", "unknown_op(u1, 20)"),
    ("ts_mean(u1 * (20), 1)", "ts_mean(u1 * (20), 1)"),
    ("signed_power(ts_mean(u1, 20), 2)", "signed_power(ts_mean(u1, 40), 2)"),
    # Malformed expressions are left alone.
    ("ts_mean(u1, 20", "ts_mean(u1, 20"),
    ("ts_mean(u1, 20) $", "ts_mean(u1, 20) $"),
])
def test_only_lookback_windows_are_lengthened(expression, longer):
    assert _bump_lookbacks(expression, OPS) == longer


def test_only_lookback_windows_are_shortened():
    assert _shrink_lookbacks(
        "signed_power(ts_mean(u1, 60) + ts_delta(u2, 5), 20)", OPS
    ) == "signed_power(ts_mean(u1, 30) + ts_delta(u2, 5), 20)"


def test_proposed_repairs_keep_the_exponent():
    widened = by_strategy(propose("high_turnover"))["widen_lookback_windows"]
    assert widened["valid"]
    assert widened["repaired_expression"] == EXPRESSION.replace("20", "40")


@pytest.mark.parametrize("decay, expected", [
    (0, 4), (4, 8), (10, 18), (None, 8)
])
def test_decay_is_increased_from_its_real_value(decay, expected):
    repair = by_strategy(propose("high_turnover", decay=decay))["increase_decay"]
    assert repair["settings"]["decay"] == expected


def test_high_decay_is_never_lowered():
    repairs = by_strategy(propose("high_turnover", decay=30))
    assert "increase_decay" not in repairs
    assert repairs and all(
        r["settings"]["decay"] == 30 for r in repairs.values()
    )


def test_repairs_that_change_nothing_are_dropped():
    assert "tighten_truncation" in by_strategy(propose("concentrated_weight"))
    repairs = by_strategy(propose("concentrated_weight", truncation=0.03))
    assert list(repairs) == ["wrap_winsorize"]


def test_settings_are_stored_and_reported(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    engine = OptimizationEngine(
        conn, _policy(), _cat(), OperatorIndex(OPERATORS), _regional()
    )
    hyp = engine.seed_hypotheses("USA", "TOP3000", limit=1)[0]
    hyp_id = hyp["hypothesis_id"]
    candidate = engine.expand_hypothesis(hyp_id)["candidates"][0]
    record = engine._enqueue_candidate(
        hyp, candidate["expression"], candidate["settings"], "initial", 0.5
    )["record"]
    outcome = engine.process_completed_result(hyp_id, record["id"], {
        "simulation_status": "COMPLETE", "simulation_id": "s1",
        "alpha_id": "a1",
        "metrics": {"sharpe": 2.0, "fitness": 0.8, "turnover": 0.5},
    })

    stored = engine.registry.list_repairs(hyp_id)
    proposed = [r for r in outcome["repairs"] if r["valid"]]
    assert stored and len(stored) == len(proposed)
    for row, repair in zip(stored, proposed):
        assert row["repaired_settings"] == repair["settings"]
        assert row["parent_settings"] == candidate["settings"]

    generate_all_reports(conn, load_config(), output_dir=tmp_path)
    report = (tmp_path / "automatic_repair_report.md").read_text()
    before = candidate["settings"]["decay"]
    after = by_strategy(proposed)["increase_decay"]["settings"]["decay"]
    assert f"| increase_decay | decay {before} → {after} |" in report


def test_existing_database_is_upgraded_without_losing_repairs(tmp_path):
    path = tmp_path / "old.db"
    conn = connect(path)
    HypothesisRegistry(conn)
    for column in ("parent_settings_json", "repaired_settings_json"):
        conn.execute(f"ALTER TABLE hypothesis_repairs DROP COLUMN {column}")
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        "INSERT INTO hypothesis_repairs (hypothesis_id, parent_expression, "
        "repaired_expression, failure_category, failure_subcategory, "
        "repair_strategy, operator_count, distinct_field_count, "
        "validation_result, created_at) "
        "VALUES ('H', 'a', 'a', 'c', 's', 'increase_decay', 1, 2, 'valid', 't')"
    )
    conn.commit()
    conn.close()

    conn = sqlite3.connect(path)
    HypothesisRegistry(conn)
    [repair] = HypothesisRegistry(conn).list_repairs()  # twice is harmless
    assert repair["repair_strategy"] == "increase_decay"
    assert repair["repaired_settings"] is None
    generate_all_reports(conn, load_config(), output_dir=tmp_path)
    assert "not recorded" in (
        tmp_path / "automatic_repair_report.md"
    ).read_text()
